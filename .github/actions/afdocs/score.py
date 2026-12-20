"""Score one public Furatena deployment. Run only against a trusted publication URL."""

import argparse
import json
import os
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

VERSION = "0.18.7"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
LIMIT = 6


class NoRedirect(HTTPRedirectHandler):
    """A stale host or a login redirect is not a public sitemap."""

    def redirect_request(self, req, fp, code, msg, headers, newurl) -> None:
        return None


def site_url(value: str) -> str:
    site = value.rstrip("/")
    parts = urlsplit(site)
    if (
        not parts.hostname
        or parts.scheme != "https"
        or parts.username is not None
        or parts.query
        or parts.fragment
        or not safe_path(parts.path or "/")
        or re.search(r"[\s\\,?#]", site)
    ):
        raise ValueError("Expected a public HTTPS site URL, including any project prefix")
    return site


def safe_path(path: str) -> bool:
    decoded = unquote(path)
    return (
        path.startswith("/")
        and not re.search(r"[\x00-\x20\\,?#%]", decoded)
        and "//" not in decoded
        and not set(decoded.split("/")) & {".", ".."}
    )


def sitemap(url: str) -> ET.Element:
    with build_opener(NoRedirect).open(url, timeout=20) as response:
        body = response.read(4_194_305)
    if len(body) > 4_194_304 or b"<!DOCTYPE" in body.upper():
        raise ValueError("Unexpected sitemap. Supply an explicit list of pages.")
    return ET.fromstring(body)


def discover(site: str) -> list[str]:
    """Only follow Furatena's public mount indexes inside this project."""
    index = sitemap(site + "/sitemap.xml")
    paths = set()
    if index.tag == NS + "sitemapindex":
        shards = sorted(
            loc.text
            for loc in index.iter(NS + "loc")
            if loc.text
            and loc.text.startswith(site + "/sitemaps/")
            and safe_path(loc.text[len(site) :])
            and loc.text.endswith(".xml")
        )
        if not shards or len(shards) > 32:
            raise ValueError("No in-scope mounts or too many mounts. Supply explicit paths.")
        maps = (sitemap(url) for url in shards)
    else:
        maps = (index,)
    for tree in maps:
        if tree.tag != NS + "urlset":
            raise ValueError("Expected a public sitemap URL set")
        for loc in tree.iter(NS + "loc"):
            if loc.text and loc.text.startswith(site + "/"):
                path = loc.text[len(site) :]
                if safe_path(path) and path.endswith(("/", ".html")):
                    paths.add(path)
    if not paths:
        raise ValueError("No public pages under the deployment URL. Check the site base URL.")
    # Favor a first visit, an actual task and a reference over generated API listings.
    priority = [
        "/",
        "/docs/",
        "/docs/get-started/installation/",
        "/docs/get-started/quickstart/",
        "/docs/about/architecture/",
        "/docs/reference/",
        "/docs/get-started/",
        "/docs/guides/write-a-guide/",
        "/docs/reference/frontmatter/",
    ]
    ordered = [p for p in priority if p in paths]
    rest = sorted(paths.difference(ordered), key=lambda p: (not p.startswith("/docs/"), p))
    return (ordered + rest)[:LIMIT]


def audit(site: str, paths: list[str], output: Path) -> dict:
    if (
        not 1 <= len(paths) <= LIMIT
        or len(set(paths)) != len(paths)
        or not all(map(safe_path, paths))
    ):
        raise ValueError("Choose one to six distinct site-relative paths starting with /")
    urls = [site + path for path in paths]
    # Keep repository-local npm binaries and afdocs config out of the measurement.
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run(
            [
                "npx",
                "--yes",
                f"afdocs@{VERSION}",
                "check",
                site,
                "--urls",
                ",".join(urls),
                "--sampling",
                "curated",
                "--max-concurrency",
                "2",
                "--request-delay",
                "200",
                "--format",
                "json",
                "--score",
                "--fixes",
                "--verbose",
            ],
            cwd=work,
            stdout=subprocess.PIPE,
            timeout=240,
            check=False,
        )
    output.write_bytes(result.stdout)
    if result.returncode not in (0, 1):
        result.check_returncode()
    data = json.loads(result.stdout)
    if (
        data["url"] != site
        or data["testedPages"] != len(paths)
        or data["samplingStrategy"] != "curated"
    ):
        raise ValueError("afdocs did not test the requested site and sample")
    checks = data["results"]
    statuses = {c["id"]: c["status"] for c in checks}
    if (
        not checks
        or len(statuses) != len(checks)
        or not set(statuses.values()) <= {"pass", "warn", "fail", "skip"}
        or data["summary"]["error"]
        or data["summary"]["total"] != len(checks)
    ):
        raise ValueError("Missing, duplicate or errored afdocs results")
    tested = next(c for c in checks if c["id"] == "http-status-codes")
    if sorted(p["url"] for p in tested["details"]["pageResults"]) != sorted(urls):
        raise ValueError("afdocs reported a different set of pages")
    score = data["scoring"]["overall"]
    if type(score) is not int or not 0 <= score <= 100:
        raise ValueError("Invalid afdocs score")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site")
    parser.add_argument("--paths", default="", help="Comma-separated paths relative to the site")
    parser.add_argument("--minimum", type=int, default=0, choices=range(101), metavar="0..100")
    parser.add_argument("--output", type=Path, default=Path("afdocs.json"))
    args = parser.parse_args()
    site = site_url(args.site)
    paths = [p.strip() for p in args.paths.split(",")] if args.paths else discover(site)
    data = audit(site, paths, args.output)
    score = data["scoring"]["overall"]
    lines = [f"## Agent readiness · {score}/100", "", f"afdocs {VERSION} · {len(paths)} pages", ""]
    for result in data["results"]:
        if result["status"] != "pass":
            lines.append(f"- {result['status']} · {result['id']}")
    lines.extend(["", "See the JSON artifact for page URLs and suggested fixes."])
    print("\n".join(lines))
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(target).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if target := os.environ.get("GITHUB_OUTPUT"):
        with Path(target).open("a", encoding="utf-8") as stream:
            print(f"score={score}", file=stream)
    if score < args.minimum:
        raise SystemExit(f"Agent score {score} is below the required {args.minimum}")


if __name__ == "__main__":
    main()
