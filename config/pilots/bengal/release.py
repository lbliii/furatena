"""Build a new public Bengal snapshot and verify its frozen reader before promotion."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import yaml

HERE = Path(__file__).resolve().parent
QUESTIONS = (
    ("web-runtime", "ASGI", "pounce:latest:docs/extending/asgi-bridge"),
    ("content-tools", "highlighting", "rosettes:latest:docs/highlighting"),
    ("build-a-site", "components", "plume:latest:shared-components"),
    ("chirp", "routing", "chirp:latest:docs/build-apps/pages-navigation/filesystem-routing"),
    ("patitas", "markdown", "patitas:latest:docs/syntax"),
    ("bengal-stack", "installation", "patitas:latest:docs/get-started/installation"),
)
LIBRARIES = {"chirp", "pounce", "patitas", "rosettes", "plume"}


def _unique(entries: list[tuple[str, str]]) -> dict[str, str]:
    pins = dict(entries)
    if len(pins) != len(entries):
        raise ValueError("Give every library exactly one revision in the Bengal release.")
    return pins


def load_pins(path: Path) -> dict[str, str]:
    pins = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if (
        not isinstance(pins, dict)
        or pins.keys() != LIBRARIES
        or not all(
            isinstance(pin, str) and re.fullmatch("[0-9a-f]{40}", pin) for pin in pins.values()
        )
    ):
        raise ValueError("Pin all five Bengal libraries to full Git commits before building.")
    return pins


def resolve_heads(pins: dict[str, str], refresh: list[str]) -> dict[str, str]:
    """Resolve only selected tracked branches. A failed lookup cannot advance a pin."""
    config = yaml.safe_load((HERE / "mounts.yaml").read_text(encoding="utf-8"))
    tracks = {m["id"]: m["source"] for m in config["mounts"]}
    candidate = pins.copy()
    for name in sorted(set(refresh)):
        source = tracks[name]
        ref = f"refs/heads/{source['ref']}"
        result = subprocess.run(
            ["git", "ls-remote", "--exit-code", "--refs", source["repo"], ref],
            timeout=60,
            check=True,
            capture_output=True,
            text=True,
        )
        sha, _, branch = result.stdout.strip().partition("\t")
        if branch != ref or not re.fullmatch("[a-f0-9]{40}", sha):
            raise ValueError(
                f"Check the upstream branch for {name} before refreshing its revision."
            )
        candidate[name] = sha
    return candidate


def prepare(root: Path, pins: dict[str, str]) -> None:
    """Assemble a disposable app. Never mutate the pilot or an existing release."""
    config = yaml.safe_load((HERE / "mounts.yaml").read_text(encoding="utf-8"))
    mounts = config["mounts"]
    if len(mounts) != len(pins) or {m["id"] for m in mounts} != pins.keys():
        raise ValueError("Align the Bengal pilot mounts and pins before building.")
    home = (HERE / "index.md").read_text(encoding="utf-8")
    for mount in mounts:
        name = mount["id"]
        mount["default"] = False
        mount["source"]["ref"] = pins[name]
        repo = mount["source"]["repo"].removesuffix(".git")
        home += f"\n- [{mount['label']}]({repo}/tree/{pins[name]})"
    mounts.insert(
        0,
        {"id": "library", "label": "Bengal libraries", "default": True, "content_root": "landing"},
    )
    (root / "pins.json").write_text(
        json.dumps(pins, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    shutil.copytree(HERE.parents[2] / "app/theme/assets/branding", root / "theme/assets/branding")
    (root / "landing").mkdir()
    (root / "landing/_index.md").write_text(home + "\n", encoding="utf-8")
    (root / "mounts.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    site = yaml.safe_load((HERE / "docs.yaml").read_text(encoding="utf-8"))
    site["theme"].pop("templates", None)
    # The product homepage reads its own sections and omits the guide body.
    site["views"]["home"] = site["views"]["doc"]
    (root / "docs.yaml").write_text(yaml.safe_dump(site, sort_keys=False), encoding="utf-8")
    for name in ("search-scopes.json", "collections.yaml", "rewrites.yaml"):
        shutil.copyfile(HERE / name, root / name)


async def verify(root: Path, pins: dict[str, str]) -> dict:
    """Query the public preview without using a working Git checkout."""
    from chirp.testing import TestClient

    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.mcp import FuraMCPServer, MCPAccessPolicy
    from furatena.catalog.runtime import ServeConfig, ServeMode

    docs = DocsApp.from_paths(
        root / "docs.yaml",
        repo_root=root,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, root / "frozen", True, False),
    )
    mcp = FuraMCPServer(
        docs,
        policy=MCPAccessPolicy(
            transport="remote", actor="anonymous", site="bengal", tenant="public"
        ),
    )
    expected = {
        "web-runtime": {"chirp", "pounce"},
        "content-tools": {"patitas", "rosettes"},
        "build-a-site": LIBRARIES - {"pounce"},
        "chirp": {"chirp"},
        "patitas": {"patitas"},
        "bengal-stack": LIBRARIES,
    }
    results = []
    async with TestClient(docs.create_app()) as client:

        async def fetch(path: str):
            response = await client.get(path)
            if response.status != 200:
                raise ValueError(
                    f"Bengal preview failed at {path}. Check the frozen page before promotion."
                )
            return response

        await fetch("/readyz")
        await fetch("/docs-theme/branding/favicon.svg")
        await fetch("/docs-theme/branding/site.webmanifest")
        landing = await fetch("/")
        if (
            "Explore the Bengal libraries" not in landing.text
            or "scope=web-runtime" not in landing.text
            or any(f"github.com/lbliii/{name}/edit/" not in landing.text for name in pins)
        ):
            raise ValueError("Restore the Bengal landing page before promoting this snapshot.")
        # Machine-readable resources are served by routes outside the page graph.
        # Check those URLs directly, alongside any unresolved cross-library links.
        for mount in docs.catalog.source_health()["mounts"]:
            links = mount["link_integrity"]
            if links["truncated"]:
                raise ValueError("Review all Bengal cross-library links before promotion.")
            for edge in links["broken_cross_shard_links"]:
                await fetch(
                    edge["target"].rstrip("/")
                    if edge["target"].endswith(".txt/")
                    else edge["target"]
                )
        mappings = yaml.safe_load((root / "rewrites.yaml").read_text(encoding="utf-8"))
        for rule in mappings["prefixes"]:
            path, _, fragment = rule["to"].partition("#")
            target = await fetch(path if path.endswith(".txt") else path.rstrip("/") + "/")
            if fragment and f'id="{fragment}"' not in target.text:
                raise ValueError(f"Repair the Bengal destination {path}#{fragment} before release.")
        for page in docs.catalog.nodes:
            if 'href="/docs/' in docs.catalog.body_html(page):
                raise ValueError(f"Resolve unscoped links on {page.url} before publishing Bengal.")
        for scope, query, target in QUESTIONS:
            params = urlencode({"scope": scope, "q": query})
            api = json.loads((await fetch("/search/semantic?" + params)).text)
            agent = mcp.call_tool("semantic_search", {"scope": scope, "query": query})[
                "structuredContent"
            ]
            hits = api["results"]
            reader = await fetch("/search?" + params)
            pages = re.findall(
                r'class="search-product-card__title">\s*<a href="([^"]+)"', reader.text
            )
            if (
                {item["mount"] for item in api["coverage"]["sources"]} != expected[scope]
                or any(hit["mount"] not in expected[scope] for hit in hits)
                or not hits
                or hits[0]["node_id"] != target
                or not api["coverage"]["complete"]
                or api["coverage"] != agent["coverage"]
                or [hit["node_id"] for hit in hits] != [hit["node_id"] for hit in agent["results"]]
                or pages != [urlsplit(hit["url"]).path for hit in hits]
                or any(hit["provenance"]["ref"] != pins[hit["mount"]] for hit in hits)
            ):
                raise ValueError(
                    f"Review Bengal search evidence for {scope} before promoting the snapshot."
                )
            node = mcp.call_tool("retrieve_node", {"node_id": target})["structuredContent"]
            citations = [
                chunk["url"]
                for chunk in node["chunks"]
                if chunk["text"].strip() and urlsplit(chunk["url"]).path == pages[0]
            ]
            if not citations or node["node_id"] != target or urlsplit(node["url"]).path != pages[0]:
                raise ValueError(f"Restore a readable MCP citation for {target} before promotion.")
            await fetch(pages[0])
            results.append(
                {
                    "scope": scope,
                    "query": query,
                    "first": target,
                    "path": pages[0],
                    "citation": citations[0],
                }
            )
        if (await client.get("/search/semantic?scope=unknown&q=ASGI")).status != 400:
            raise ValueError("Unknown Bengal scopes must fail before this snapshot can ship.")
    return {
        "sources": pins,
        "questions": results,
        "manifest_sha256": hashlib.sha256(
            (root / "frozen/freeze.manifest.json").read_bytes()
        ).hexdigest(),
    }


def build(output: Path, pins: dict[str, str]) -> None:
    """A failed build leaves the previous edition untouched."""
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new output directory for each Bengal release.")
    with tempfile.TemporaryDirectory(dir=output.parent) as name:
        temp = Path(name)
        root = temp / "candidate"
        root.mkdir()
        prepare(root, pins)
        fura = [str(Path(sys.executable).with_name("fura")), "--app-root", str(root)]
        subprocess.run([*fura, "check", "--content-only"], check=True, timeout=600)
        subprocess.run(
            [*fura, "build", "--catalog-only", "--full", "--workers", "1"], check=True, timeout=600
        )
        (root / ".docs-cache").rename(temp / "sources")
        report = asyncio.run(verify(root, pins))
        (root / "evidence.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        if (root / ".docs-cache").exists():
            (root / ".docs-cache").rename(temp / "verification-cache")
        root.rename(output)
        print(json.dumps(report, indent=2, sort_keys=True))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pins", type=Path, default=HERE / "pins.json")
    parser.add_argument(
        "--refresh",
        action="append",
        choices=sorted(LIBRARIES),
        default=[],
        help="Use the current upstream commit for one library. Repeat to select more libraries.",
    )
    args = parser.parse_args()
    build(args.output.absolute(), resolve_heads(load_pins(args.pins), args.refresh))


if __name__ == "__main__":
    main()
