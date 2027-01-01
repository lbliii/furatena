"""Verify public link previews in a static export or final deployment directory."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import deque
from collections.abc import Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

from furatena.catalog.artifact_audit import (
    ArtifactAuditFinding,
    ArtifactReference,
    _audit_worker_count,
    _HTMLReferenceParser,
    check_social_image,
)


def _local(root: Path, path: str) -> Path:
    """Resolve only project-local artifacts, including through symlinks."""
    parts = unquote(path).removesuffix("/").split("/")
    if path == "":
        return root
    if any(p in ("", ".", "..") for p in parts) or any(c in path for c in "?#\\"):
        raise ValueError(f"Use a path within the export directory, got {path!r}.")
    target = root.joinpath(*parts).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"Keep the artifact {path} inside the export directory.")
    return target


def _locations(path: Path, tag: str) -> set[str]:
    try:
        tree = ElementTree.parse(path)
    except ElementTree.ParseError as exc:
        raise ValueError(f"Repair the malformed XML in the sitemap {path}. {exc}.") from exc
    return {item.text or "" for item in tree.findall(f"{{*}}{tag}/{{*}}loc")}


class _DeferredImageChecks:
    """Decode social images on worker threads while keeping serial error order.

    Each check is queued where the serial loop would have decoded the image.
    Queued checks are settled in queue order before the loop reports any later
    error, and once more at the end, so the first failure reported is the one
    the serial loop reports.
    """

    def __init__(self, workers: int) -> None:
        self.workers = workers
        self.pool: ThreadPoolExecutor | None = None
        self.pending: deque[
            tuple[Future[ArtifactAuditFinding | None] | None, ArtifactAuditFinding | None]
        ] = deque()

    def submit(self, reference: ArtifactReference, image: Path) -> None:
        if self.workers > 1:
            if self.pool is None:
                self.pool = ThreadPoolExecutor(max_workers=self.workers)
            self.pending.append(
                (self.pool.submit(check_social_image, reference, image, generated=True), None)
            )
        else:
            self.pending.append((None, check_social_image(reference, image, generated=True)))

    def settle(self) -> None:
        while self.pending:
            future, failure = self.pending.popleft()
            if future is not None:
                failure = future.result()
            if failure:
                raise ValueError(failure.format())

    def close(self) -> None:
        if self.pool is not None:
            self.pool.shutdown(wait=True, cancel_futures=True)
            self.pool = None


@contextmanager
def _settled_before_errors(checks: _DeferredImageChecks) -> Iterator[None]:
    """Report an earlier queued image failure before an error raised in this block."""
    try:
        yield
    except Exception:
        checks.settle()
        raise


class PreviewCache:
    """Memoize verified page/image associations in private build state."""

    def __init__(self, path: Path, hashes: Mapping[str, str], *, reuse: bool) -> None:
        from furatena.catalog.deployment_manifest import read_deployment_manifest

        self.path = path
        self.hashes = hashes
        prior = read_deployment_manifest(path) if reuse else None
        self.previous = prior.fingerprints if prior and prior.target == "preview-v1" else {}
        self.current: dict[str, list[str]] = {}

    def key(self, relative: str, url: str, kind: str) -> str:
        payload = [relative, url, kind, self.hashes.get(relative)]
        return hashlib.sha256(json.dumps(payload).encode()).hexdigest() if payload[-1] else ""

    def verified_images(self, key: str) -> tuple[str, str] | None:
        row = self.previous.get(key)
        if not key or not isinstance(row, list) or len(row) != 4:
            return None
        if not all(isinstance(value, str) and value for value in row):
            return None
        if any(self.hashes.get(row[i]) != row[i + 1] for i in (0, 2)):
            return None
        self.current[key] = row
        return row[0], row[2]

    def save(self) -> None:
        from furatena.catalog.deployment_manifest import (
            DeploymentManifest,
            write_deployment_manifest,
        )

        write_deployment_manifest(
            self.path,
            DeploymentManifest(
                target="preview-v1",
                mode="static",
                page_count=len(self.current),
                fingerprints=self.current,
            ),
        )


def verify_previews(
    root: Path,
    site_url: str,
    pages: Mapping[str, str],
    *,
    scope: str = "",
    indexes: tuple[str, ...] = ("/sitemap.xml",),
    cache: PreviewCache | None = None,
) -> None:
    """Check independently expected routes, even if their entire head is missing."""
    root = root.resolve()
    base = site_url.rstrip("/")
    parsed = urlsplit(base)
    if (
        parsed.scheme not in ("https", "http")
        or not parsed.hostname
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(f"Use an absolute public site URL, got {site_url!r}.")
    listed: set[str] = set()
    for index in indexes:
        # Tenant indexes advertise scoped shards. The static sidecar directory
        # and the canonical document URLs are relative to the tenant.
        directory = index.removeprefix(scope).removesuffix("sitemap.xml") + "sitemaps/"
        public_dir = base + scope + directory
        for shard in sorted(_locations(_local(root, index[1:]), "sitemap")):
            if not shard.startswith(public_dir):
                raise ValueError(f"Expected a project sitemap under {public_dir}, got {shard}.")
            name = shard.removeprefix(public_dir)
            if "/" in name or not name.endswith(".xml"):
                raise ValueError(f"Use a single XML filename for the sitemap at {shard}.")
            listed.update(_locations(_local(root, directory[1:] + name), "url"))

    seen: set[Path] = set()
    checks = _DeferredImageChecks(_audit_worker_count())
    try:
        with _settled_before_errors(checks):
            _verify_pages(root, base, pages, scope, listed, cache, checks, seen)
        checks.settle()
    finally:
        checks.close()
    if cache:
        cache.save()


def _verify_pages(
    root: Path,
    base: str,
    pages: Mapping[str, str],
    scope: str,
    listed: set[str],
    cache: PreviewCache | None,
    checks: _DeferredImageChecks,
    seen: set[Path],
) -> None:
    for route, kind in sorted(pages.items()):
        url = base + route.removeprefix(scope)
        if not route.startswith("/") or url not in listed:
            raise ValueError(f"Include the public page {url} in the project sitemap.")
        relative = route[1:]
        if not relative.endswith(".html"):
            relative = relative.rstrip("/") + "/index.html" if relative else "index.html"
        path = _local(root, relative)
        key = cache.key(path.relative_to(root).as_posix(), url, kind) if cache else ""
        # Sitemap membership and image uniqueness are global invariants. Recheck
        # them even when both social cards and the HTML match a verified page.
        if cache and (images := cache.verified_images(key)):
            for name in images:
                image = _local(root, name)
                if image in seen:
                    raise ValueError(f"Use distinct social images for each page at {url}.")
                seen.add(image)
            continue
        parser = _HTMLReferenceParser(source=path, referrer=url)
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                head, end, _ = line.partition("</head>")
                parser.feed(head)
                if end:
                    break
        parser.close()
        if findings := parser.social_findings(expected_url=url, page_type=kind):
            raise ValueError(findings[0].format())
        verified: list[str] = []
        for field in ("og:image", "twitter:image"):
            src = parser.metadata[field]
            if not src.startswith(base + "/og/") or not re.fullmatch(
                r"[\w.~_-]+", src.removeprefix(base + "/og/")
            ):
                raise ValueError(f"{url}: use an absolute {field} under {base}/og/, got {src}.")
            image = _local(root, src[len(base) + 1 :])
            if image in seen:
                raise ValueError(f"{url}: use a distinct {field} for each page, got {src}.")
            seen.add(image)
            ref = ArtifactReference(path, url, src, field)
            checks.submit(ref, image)
            if cache and key:
                name = image.relative_to(root).as_posix()
                verified.extend((name, cache.hashes.get(name, "")))
        if cache and key and all(verified):
            cache.current[key] = verified


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--site-url", required=True, help="Public URL including the project path")
    parser.add_argument(
        "--extra-page",
        action="append",
        default=[],
        help="Additional website page relative to the project root (repeatable)",
    )
    args = parser.parse_args(argv)
    try:
        root = args.output_dir.resolve()
        prefix = urlsplit(args.site_url).path.rstrip("/")
        catalog = json.loads(_local(root, "catalog.json").read_bytes().decode("utf-8"))
        pages = {}
        for item in catalog["pages"]:
            path = item["url"]
            if not isinstance(path, str) or not path.startswith(prefix + "/"):
                raise ValueError(f"Expected a catalog page under {prefix}/, got {path!r}.")
            route = path.removeprefix(prefix)
            pages[route] = "website" if route == "/" else "article"
        if "/" not in pages or len(pages) != catalog["page_count"]:
            raise ValueError("Restore the homepage and all unique catalog pages before publishing.")
        for extra in args.extra_page:
            pages["/" + extra] = "website"
        verify_previews(root, args.site_url, pages)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        print(f"Link preview check failed: {exc}", file=sys.stderr)
        return 1
    print(f"Verified link previews for {len(pages)} pages under {args.site_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
