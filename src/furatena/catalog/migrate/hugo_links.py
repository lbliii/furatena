"""Resolve links against this import's inventory, even for a write-free dry run."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from functools import partial
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

# Ignore examples and translator comments. Replace just the path so a source
# query, fragment and optional Markdown title stay exactly as authored.
_LINK = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?^[ \t]*(?P=fence)[ \t]*$"
    r"|<!--[\s\S]*?-->|\x60+[^\x60\n]+\x60+"
    r"""|(?:(?<!!)\[(?:[^\[\]\n]|\n(?![ \t]*\n)|\[[^\[\]\n]*\])*\]\(|(?i:<a\b[^>]*?\shref\s*=\s*["']))"""
    r"""(?P<path>(?!//)[^?#)\s"'<>]+)(?P<query>\?[^#)\s"'<>]*)?(?P<fragment>#[^)\s"'<>]*)?""",
    re.MULTILINE,
)
_ASSETS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".gif",
    ".webp",
    ".avif",
)


def _canonical(path: str) -> str:
    return path.rstrip("/") + "/"


def load_link_map(file: Path | None) -> dict[str, str]:
    """Read reviewed exceptions separately from upstream redirects and page aliases."""
    if file is None:
        return {}

    def unique_entries(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        entries = dict(pairs)
        if len(entries) != len(pairs):
            raise ValueError("Use each source path only once in the link map.")
        return entries

    data = json.loads(file.read_text(encoding="utf-8"), object_pairs_hook=unique_entries)
    if not isinstance(data, dict):
        raise ValueError("Provide a JSON object mapping missing paths to replacement URLs.")
    rules: dict[str, str] = {}
    for source, target in data.items():
        if (
            not isinstance(target, str)
            or not re.fullmatch(r"/(?!/)[\w./-]+", source)
            or not re.fullmatch(r"(?:https://[\w.-]+)?/(?!/)[\w./-]*(?:#[\w.-]+)?", target)
            or ".." in source.split("/")
            or ".." in target.partition("#")[0].split("/")
            or _canonical(source) in rules
        ):
            raise ValueError(
                f"Check link map entry {source!r}. Use a unique root path and a local or HTTPS destination."
            )
        rules[_canonical(source)] = target
    return rules


def local_redirects(root: Path) -> dict[str, str]:
    """Follow only unconditional literal local redirects, in file order."""
    rules: dict[str, str] = {}
    for name in ("_redirects", "_redirects.base"):
        path = root / "static" / name
        if not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.partition("# ")[0].split()
            if len(parts) not in (2, 3):
                continue
            if len(parts) == 3 and parts[2].removesuffix("!") not in {"301", "302", "307", "308"}:
                continue
            src, dst = parts[:2]
            dst, sep, anchor = dst.partition("#")
            if sep and not re.fullmatch(r"[\w.-]+", anchor):
                continue
            if all(re.fullmatch(r"/(?!/)[\w./-]+", part) for part in (src, dst)):
                rules.setdefault(_canonical(src), _canonical(dst) + sep + anchor)
    return rules


def redirect_chain(path: str, rules: dict[str, str]) -> Iterator[str]:
    """Visit each path once, including the starting path, even for loops."""
    seen: set[str] = set()
    while path not in seen:
        yield path
        seen.add(path)
        base, sep, anchor = path.partition("#")
        if base not in rules:
            return
        path = rules[base]
        if "#" not in path:
            path += sep + anchor


def _hosted_page(
    root: Path,
    origin: str,
    path: str,
    outside_section: Callable[[str], bool],
    hugo_public: Path | None,
) -> str | None:
    """Keep verified static HTML or intentionally excluded content on its source site."""
    if not re.fullmatch(r"/[\w./-]+/", path) or ".." in path.split("/"):
        return None
    if not origin.startswith("https://"):
        return None
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.query
        or parsed.fragment
    ):
        return None
    if hugo_public is not None:
        # Use the old build as a route inventory only. Never import its HTML.
        relative = path.strip("/")
        for suffix in ("/index.html", ""):
            file = hugo_public / (relative + suffix)
            if file.is_file() and file.resolve().is_relative_to(hugo_public):
                return origin.rstrip("/") + "/" + relative + ("/" if suffix else "")
    if outside_section(path):
        return origin.rstrip("/") + path
    public = root / "static"
    relative = path.strip("/")
    for suffix in ("/index.html", ".html", ""):
        file = public / (relative + suffix)
        if file.suffix == ".html" and file.is_file() and file.resolve().is_relative_to(public):
            return (
                origin.rstrip("/") + "/" + relative + ("/" if suffix == "/index.html" else suffix)
            )
    return None


class ImportLinks:
    """Collect compact source references while the Markdown is already in memory."""

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.sources: dict[str, dict[Path, str]] = defaultdict(dict)
        self.languages: dict[Path, str] = {}
        self.urls: dict[Path, str] = {}
        self.relative: dict[str, set[str]] = defaultdict(set)

    def collect(self, body: str, source: str, destination: Path, lang: str, url: str) -> None:
        self.urls[destination] = url
        self.languages[destination] = lang
        for match in _LINK.finditer(body):
            target = match["path"]
            if target and ":" not in target and not target.lower().endswith(_ASSETS):
                path = _canonical(urljoin(url, target))
                if not target.startswith(("/", ".")) and "/" in target:
                    self.relative[path].add(_canonical("/" + target))
                self.counts[path] += 1
                self.sources[path][destination] = source

    def resolve(
        self,
        *,
        root: Path,
        origin: str,
        published: set[str],
        hugo_public: Path | None,
        locales: tuple[str, ...],
        outside_section: Callable[[str], bool],
        aliases: list[tuple[str, str]],
        redirects: dict[str, str],
        write: bool,
        link_map: dict[str, str],
    ) -> dict[str, Any]:
        rules = dict(redirects)
        rules.update({_canonical(src): dst for src, dst in aliases})
        rewritten: dict[str, str] = {}
        affected: set[Path] = set()
        broken: Counter[str] = Counter()
        changes: list[dict[str, Any]] = []
        folded: dict[str, str | None] = {}

        # A language-specific page can be absent from the default language.
        # Only infer the prefix if every referring page agrees on the language.
        def local_target(path: str) -> str | None:
            langs = {self.languages[dest] for dest in self.sources[path]}
            if len(langs) == 1:
                lang = next(iter(langs))
                candidate = f"/{lang}{path}"
                if lang in locales and candidate in published:
                    return candidate
            return None

        for route in published:
            key = route.casefold()
            folded[key] = None if key in folded else route

        def resolve_path(path: str) -> str | None:
            clean = re.sub(r"/+", "/", path).removesuffix(".md/")
            clean = _canonical(clean)
            first, _, rest = clean.lstrip("/").partition("/")
            prefix = f"/{first}" if first in locales else ""
            bare = f"/{rest}" if prefix else clean
            chain = list(redirect_chain(clean, rules))
            if prefix and len(chain) == 1:
                chain.extend(prefix + dest for dest in redirect_chain(bare, rules) if dest != bare)
            for candidate in chain:
                base, sep, fragment = candidate.partition("#")
                actual = base if base in published else folded.get(base.casefold())
                if actual:
                    return actual + sep + fragment
            last, sep, anchor = chain[-1].partition("#")
            hosted = _hosted_page(root, origin, last, outside_section, hugo_public)
            if not hosted and prefix and last.startswith(prefix + "/"):
                hosted = _hosted_page(
                    root, origin, last[len(prefix) :], outside_section, hugo_public
                )
            if hosted:
                return hosted + sep + anchor
            return None

        for path, count in self.counts.items():
            if path in published:
                continue
            target = resolve_path(path) or local_target(path)
            # A relative URL normally resolves against the current document.
            # Recover a missing leading slash only for a verified root route.
            candidates = self.relative.get(path, set())
            if target is None and len(candidates) == 1:
                target = resolve_path(next(iter(candidates)))
            reviewed = False
            if target is None and path in link_map:
                mapped = link_map[path]
                if mapped.startswith("https://"):
                    target = mapped
                else:
                    base, sep, anchor = mapped.partition("#")
                    resolved = resolve_path(_canonical(base))
                    if resolved:
                        target = resolved.partition("#")[0] + sep + anchor if sep else resolved
                reviewed = target is not None
            if target is None:
                broken[path] = count
                continue
            rewritten[path] = target
            affected.update(self.sources[path])
            changes.append(
                {
                    "from": path,
                    "to": target,
                    "reviewed": reviewed,
                    "count": count,
                    "source": next(iter(self.sources[path].values())),
                }
            )

        reviewed_paths = {row["from"] for row in changes if row["reviewed"]}

        def replace(match: re.Match[str], *, url: str) -> str:
            path = match["path"]
            if not path or ":" in path:
                return match[0]
            key = _canonical(urljoin(url, path))
            if (target := rewritten.get(key)) is None:
                return match[0]
            base, sep, anchor = target.partition("#")
            fragment = match["fragment"] or (sep + anchor)
            if key in reviewed_paths and sep:
                fragment = sep + anchor
            return (
                match[0][: match.start("path") - match.start()]
                + base
                + (match["query"] or "")
                + fragment
            )

        if write:
            for dest in sorted(affected):
                header, boundary, body = dest.read_text(encoding="utf-8").partition("\n---\n")
                dest.write_text(
                    header + boundary + _LINK.sub(partial(replace, url=self.urls[dest]), body),
                    encoding="utf-8",
                )

        source_prefix = origin.rstrip("/") + "/"
        return {
            "total_internal_links": self.counts.total(),
            "broken_count": broken.total(),
            "unique_broken_targets": len(broken),
            "unresolved": [
                {"target": target, "count": count, "sources": list(self.sources[target].values())}
                for target, count in broken.most_common()
            ],
            "top_broken": [
                {
                    "target": target,
                    "count": count,
                    "source": next(iter(self.sources[target].values())),
                }
                for target, count in broken.most_common(25)
            ],
            "rewrites": changes,
            "reviewed_count": sum(self.counts[key] for key in reviewed_paths),
            "unused_link_map": sorted(link_map.keys() - reviewed_paths),
            "redirected_count": sum(
                self.counts[p] for p, t in rewritten.items() if t.startswith("/")
            ),
            "source_hosted_count": sum(
                self.counts[p]
                for p, t in rewritten.items()
                if t.startswith("https://") and t.startswith(source_prefix)
            ),
            "external_count": sum(
                self.counts[p]
                for p, t in rewritten.items()
                if t.startswith("https://") and not t.startswith(source_prefix)
            ),
        }


class _ArticleLinks(HTMLParser):
    """Collect navigable targets without treating commented examples as links."""

    def __init__(self) -> None:
        super().__init__()
        self.urls: list[str] = []
        self.anchors: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if identity := attributes.get("id"):
            self.anchors.add(identity)
        if tag == "a" and (name := attributes.get("name")):
            self.anchors.add(name)
        if tag in {"a", "img"}:
            url = attributes.get("href" if tag == "a" else "src")
            if url:
                self.urls.append(url)


def audit_rendered_articles(directory: Path) -> dict[str, Any]:
    """Check published article links, including relative links and locale fallback copies.

    Resolve against an inventory, never the filesystem or network via authored URLs.
    Count fragment failures separately from missing paths. Only test fragments
    on pages with an article, using actual IDs and legacy named anchors.
    """
    manifest = directory / "export.manifest.json"
    prefix = ""
    if manifest.is_file():
        prefix = (json.loads(manifest.read_bytes()).get("base_path") or "").rstrip("/")
    files = {
        p.relative_to(directory).as_posix()
        for p in directory.rglob("*")
        if p.is_file() and not p.is_symlink()
    }
    targets = {f"{prefix}/{name}" for name in files}
    targets.update(
        path.removesuffix("index.html") for path in tuple(targets) if path.endswith("/index.html")
    )
    missing: Counter[str] = Counter()
    sources: dict[str, set[str]] = defaultdict(set)
    checked = 0
    anchors: dict[str, set[str]] = {}
    references: Counter[tuple[str, str]] = Counter()
    referring: dict[tuple[str, str], set[str]] = defaultdict(set)
    for name in sorted(files):
        if Path(name).name != "index.html":
            continue
        source = f"{prefix}/{name.removesuffix('index.html')}"
        html = (directory / name).read_text(encoding="utf-8")
        start = html.find('<div class="docs-content ')
        if start < 0:
            continue
        end = html.find("</article>", start)
        parser = _ArticleLinks()
        parser.feed(html[start : end if end >= 0 else None])
        parser.close()
        anchors[source] = parser.anchors
        for url in parser.urls:
            if url.startswith("//"):
                continue
            try:
                parts = urlsplit(urljoin(source, url))
            except ValueError:
                target = url
            else:
                if parts.scheme or parts.netloc:
                    continue
                target = unquote(parts.path)
                fragment = unquote(parts.fragment.partition(":~:")[0])
                if fragment and fragment.casefold() != "top":
                    article = target.removesuffix("/index.html").rstrip("/") + "/"
                    key = (article, fragment)
                    references[key] += 1
                    referring[key].add(source)
                if url.startswith("#"):
                    continue
            checked += 1
            if target not in targets and target + "/" not in targets:
                missing[target] += 1
                sources[target].add(source)
    unresolved = Counter()
    checked_fragments = 0
    for (article, fragment), count in references.items():
        if article not in anchors:
            continue
        checked_fragments += count
        if fragment not in anchors[article]:
            unresolved[article, fragment] = count
    return {
        "checked": checked,
        "fragments": {
            "checked": checked_fragments,
            "broken_count": unresolved.total(),
            "unique_broken_targets": len(unresolved),
            "unresolved": [
                {
                    "target": f"{article}#{fragment}",
                    "count": count,
                    "sources": sorted(referring[article, fragment]),
                }
                for (article, fragment), count in unresolved.most_common()
            ],
        },
        "broken_count": missing.total(),
        "unique_broken_targets": len(missing),
        "unresolved": [
            {"target": target, "count": count, "sources": sorted(sources[target])}
            for target, count in missing.most_common()
        ],
    }
