"""Resolve links against this import's inventory, even for a write-free dry run."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from functools import cache, partial
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlsplit
from xml.etree import ElementTree

from furatena.catalog.packaging import REFERENCE_PREFIX

# Ignore examples and translator comments. Replace just the path so a source
# query, fragment and optional Markdown title stay exactly as authored.
_LINK = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?^[ \t]*(?P=fence)[ \t]*$"
    r"|<!--[\s\S]*?-->|\x60+[^\x60\n]+\x60+"
    rf"|(?:{REFERENCE_PREFIX}"
    r"""|(?<!!)\[(?:[^\[\]\n]|\n(?![ \t]*\n)|\[[^\[\]\n]*\])*\]\(|(?i:<a\b[^>]*?\shref\s*=\s*["']))"""
    r"""(?P<path>(?!//)(?:[^?#)\s"'<>]+|(?=#)))(?P<query>\?[^#)\s"'<>]*)?(?P<fragment>#[^)\s"'<>]*)?""",
    re.MULTILINE,
)
_EXPLICIT_ANCHOR = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?^[ \t]*(?P=fence)[ \t]*$"
    r"|<!--[\s\S]*?-->|\x60+[^\x60\n]+\x60+"
    r"""|<(?:a\b[^>]*?\sname|[a-z][^>]*?\sid)=["'](?P<id>[^"']+)["']""",
    re.MULTILINE | re.IGNORECASE,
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


def load_source_sitemaps(paths: tuple[Path, ...], origin: str) -> dict[str, str]:
    """Index exact source URLs from explicitly supplied local sitemaps, never fetch."""
    if not paths:
        return {}
    if not re.fullmatch(r"https://[\w.-]+(?:/[\w.-]+)*/?", origin) or ".." in origin.split("/"):
        raise ValueError("Set an HTTPS base URL before supplying source sitemaps.")
    prefix = origin.rstrip("/") + "/"
    inventory = {}
    for file in paths:
        if not file.is_file() or file.stat().st_size > 52_428_800:
            raise ValueError(f"Provide an uncompressed sitemap file up to 50 MiB for {file}.")
        xml = file.read_text(encoding="utf-8-sig")
        if "<!DOCTYPE" in xml or "\x00" in xml:
            raise ValueError(f"Use a UTF-8 sitemap without a document type in {file}.")
        try:
            root = ElementTree.fromstring(xml)
        except ElementTree.ParseError as exc:
            raise ValueError(f"Could not parse the local sitemap XML in {file}.") from exc
        if root.tag not in {"urlset", "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset"}:
            raise ValueError(
                f"Supply individual urlset files instead of a sitemap index for {file}."
            )
        for node in root.iterfind("{*}url/{*}loc"):
            url = (node.text or "").strip()
            if not url.startswith(prefix):
                continue
            path = "/" + url.removeprefix(prefix)
            if re.fullmatch(r"/[\w./-]+", path) and not {".", "..", ""}.intersection(
                path.strip("/").split("/")
            ):
                inventory[_canonical(path)] = url
    if not inventory:
        raise ValueError("No sitemap pages matched the configured HTTPS site. Check the base URL.")
    return inventory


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
        path, sep, anchor = source.partition("#")
        key = _canonical(path) + sep + anchor
        if (
            not isinstance(target, str)
            or not re.fullmatch(r"/(?!/)[\w./-]+(?:#[\w.-]+/?)?", source)
            or not re.fullmatch(r"(?:https://[\w.-]+)?/(?!/)[\w./-]*(?:#[\w.-]+)?", target)
            or ".." in path.split("/")
            or (sep and not target.startswith("/"))
            or ".." in target.partition("#")[0].split("/")
            or key in rules
        ):
            raise ValueError(
                f"Check link map entry {source!r}. Use a unique root path and a local or HTTPS destination."
            )
        rules[key] = target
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


def _anchor_key(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFC", text).casefold() if c.isalnum())


def _fragment_reference(url: str, match: re.Match[str]) -> tuple[str, str, str] | None:
    path = match["path"]
    fragment = match["fragment"]
    if not fragment or path is None or ":" in path or fragment == "#" or ":~:" in fragment:
        return None
    label = match[0].partition("](")[0].strip("[`") if match[0].startswith("[") else ""
    return _canonical(urljoin(url, path)), unquote(fragment[1:]), label


class ImportLinks:
    """Collect compact source references while the Markdown is already in memory."""

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.sources: dict[str, dict[Path, str]] = defaultdict(dict)
        self.languages: dict[Path, str] = {}
        self.urls: dict[Path, str] = {}
        self.relative: dict[str, set[str]] = defaultdict(set)
        self.bodies: dict[str, bytes] = {}
        self.fragments: dict[Path, Counter[tuple[str, str, str]]] = defaultdict(Counter)

    def collect(self, body: str, source: str, destination: Path, lang: str, url: str) -> None:
        self.urls[destination] = url
        # Defer parsing until all forward references and aliases are known.
        # UTF-8 also keeps non-Latin sources compact during write-free imports.
        if "#" in body or "<" in body or "---" in body or "===" in body:
            self.bodies[_canonical(url)] = body.encode()
        else:
            self.bodies[_canonical(url)] = b""
        self.languages[destination] = lang
        for match in _LINK.finditer(body):
            if reference := _fragment_reference(url, match):
                self.fragments[destination][reference] += 1
            target = match["path"]
            if target and ":" not in target and not target.lower().endswith(_ASSETS):
                path = _canonical(urljoin(url, target))
                if not target.startswith(("/", ".")) and "/" in target:
                    self.relative[path].add(_canonical("/" + target))
                self.counts[path] += 1
                self.sources[path][destination] = source

    def _resolve_fragments(
        self,
        locales: tuple[str, ...],
        rewritten: dict[str, str],
        published: set[str],
        reviewed_paths: set[str],
        link_map: dict[str, str],
    ) -> tuple[
        dict[Path, dict[tuple[str, str, str], str]],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        """Repair only verified heading targets, leaving ambiguous references for review."""
        from furatena.catalog.render import DocsRenderer

        renderer = DocsRenderer()

        @cache
        def inventory(path: str) -> tuple[set[str], dict[str, set[str]]]:
            anchors: set[str] = set()
            variants: dict[str, set[str]] = defaultdict(set)
            raw = self.bodies.get(path)
            if not raw:
                return anchors, variants
            body = raw.decode()
            anchors.update(match["id"] for match in _EXPLICIT_ANCHOR.finditer(body) if match["id"])
            _, ir = renderer.parse(body)
            for heading in ir.headings:
                anchors.add(heading.anchor)
                for text in (heading.anchor, heading.text):
                    if key := _anchor_key(text):
                        variants[key].add(heading.anchor)
            return anchors, variants

        @cache
        def case_variants(path: str) -> dict[str, set[str]]:
            result: dict[str, set[str]] = defaultdict(set)
            for value in inventory(path)[0]:
                result[value.casefold()].add(value)
            return result

        def equivalent(path: str, anchor: str) -> str | None:
            # Prefer a case-only change (including explicit HTML anchors) over
            # a looser match that also discards punctuation.
            ids, variants = inventory(path)
            if anchor in ids:
                return anchor
            key = _anchor_key(anchor)
            if len(key) < 3:
                return None
            exact = case_variants(path).get(anchor.casefold(), set())
            if len(exact) == 1:
                return next(iter(exact))
            matches = variants.get(key, set())
            return next(iter(matches)) if not exact and len(matches) == 1 else None

        by_parent: dict[str, list[str]] = defaultdict(list)
        for page in self.bodies:
            by_parent[page.rstrip("/").rpartition("/")[0]].append(page)

        @cache
        def sibling_symbols(parent: str) -> dict[str, set[str]]:
            # A generated reference can span several pages in the same section.
            # Only accept qualified identifiers with a matching heading title.
            symbols: dict[str, set[str]] = defaultdict(set)
            for page in by_parent[parent]:
                ids, variants = inventory(page)
                for value in ids:
                    name = re.split(r"[-.:]", value)[-1]
                    if value != name and value in variants.get(_anchor_key(name), ()):
                        symbols[value].add(page)
            return symbols

        fixes: dict[Path, dict[tuple[str, str, str], str]] = defaultdict(dict)
        changes = []
        missing: Counter[str] = Counter()
        sources: dict[str, set[str]] = defaultdict(set)
        for dest, refs in self.fragments.items():
            lang = self.languages[dest]
            for ref, count in refs.items():
                path, anchor, label = ref
                target, sep, _ = rewritten.get(path, path).partition("#")
                if target not in published or (path in reviewed_paths and sep):
                    continue
                first, _, rest = target.lstrip("/").partition("/")
                default = "/" + rest if first in locales else target
                actual = target if target in self.bodies else default
                if actual not in self.bodies:
                    continue
                ids, variants = inventory(actual)
                if anchor in ids or anchor.casefold() == "top":
                    continue
                key = target + "#" + anchor
                rule = key
                replacement = link_map.get(rule)
                reason = "reviewed"
                if replacement:
                    page, _, section = replacement.partition("#")
                    page = _canonical(page)
                    if page not in self.bodies or (section and section not in inventory(page)[0]):
                        replacement = None
                else:
                    # Keep the requested page whenever possible. A symbol label
                    # can disambiguate obsolete numbered API anchors.
                    normalized = _anchor_key(anchor)
                    symbol = re.sub(r"-[0-9]+$", "", anchor)
                    matches = variants.get(normalized, set())
                    if (
                        label in ids
                        and len(_anchor_key(symbol)) >= 4
                        and _anchor_key(label).endswith(_anchor_key(symbol))
                    ):
                        replacement = target + "#" + label
                        reason = "symbol"
                    elif heading := equivalent(actual, anchor):
                        replacement = target + "#" + heading
                        reason = "heading"
                    elif not matches:
                        # Never jump to an unrelated third language.
                        peer = (
                            f"/{lang}{default}"
                            if lang in locales and target == default
                            else default
                        )
                        if peer != target and (heading := equivalent(peer, anchor)):
                            replacement = peer + "#" + heading
                            reason = "translation"
                        elif (
                            target == self.urls[dest]
                            and re.fullmatch(r"[A-Z][A-Za-z0-9_]{4,}", label)
                            and anchor.endswith(("-" + label, "." + label, ":" + label))
                        ):
                            parent = actual.rstrip("/").rpartition("/")[0]
                            candidates = sibling_symbols(parent).get(anchor, set())
                            if len(candidates) == 1:
                                replacement = next(iter(candidates)) + "#" + anchor
                                reason = "sibling-symbol"
                    # A reviewed move applies across translations only after
                    # exhausting the requested page and its direct counterpart.
                    if not replacement and default != target:
                        rule = default + "#" + anchor
                        if moved := link_map.get(rule):
                            page, sep, section = moved.partition("#")
                            page = _canonical(page)
                            localized = f"/{first}{page}"
                            if page in self.bodies and (
                                not section or section in inventory(page)[0]
                            ):
                                if localized in self.bodies and (
                                    not section or section in inventory(localized)[0]
                                ):
                                    page = localized
                                replacement = page + sep + section
                if replacement:
                    fixes[dest][ref] = replacement
                    changes.append(
                        {
                            "from": key,
                            **({"rule": rule} if reason == "reviewed" and rule != key else {}),
                            "to": replacement,
                            "source": self.urls[dest],
                            "count": count,
                            "reason": reason,
                        }
                    )
                else:
                    missing[key] += count
                    sources[key].add(self.urls[dest])
        self.bodies.clear()
        return (
            fixes,
            changes,
            [
                {"target": key, "count": count, "sources": sorted(sources[key])}
                for key, count in missing.most_common()
            ],
        )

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
        sitemap: dict[str, str],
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

        sitemap_hits: set[str] = set()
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
            # A saved sitemap is weaker evidence than the checked-out source,
            # a rendered build or a reviewed replacement. Never infer fragments.
            if target is None and path not in link_map:
                target = sitemap.get(path)
                if target:
                    sitemap_hits.add(path)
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

        fixes, fragment_changes, missing_fragments = self._resolve_fragments(
            locales, rewritten, published, reviewed_paths, link_map
        )
        affected.update(fixes)
        reviewed_fragments = {
            row.get("rule", row["from"]) for row in fragment_changes if row["reason"] == "reviewed"
        }

        def replace(match: re.Match[str], *, dest: Path) -> str:
            url = self.urls[dest]
            path = match["path"]
            ref = _fragment_reference(url, match)
            if ref and (resolved := fixes.get(dest, {}).get(ref)):
                new_path, sep, new_anchor = resolved.partition("#")
                return (
                    match[0][: match.start("path") - match.start()]
                    + ("" if not path and new_path == url else new_path)
                    + (match["query"] or "")
                    + sep
                    + quote(new_anchor, safe="-._~")
                )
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
                    header + boundary + _LINK.sub(partial(replace, dest=dest), body),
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
            "unresolved_fragments": missing_fragments,
            "unresolved_fragment_count": sum(row["count"] for row in missing_fragments),
            "fragment_rewrites": fragment_changes,
            "fragment_rewrite_count": sum(row["count"] for row in fragment_changes),
            "unused_link_map": sorted(link_map.keys() - reviewed_paths - reviewed_fragments),
            "redirected_count": sum(
                self.counts[p] for p, t in rewritten.items() if t.startswith("/")
            ),
            "sitemap_count": sum(self.counts[p] for p in sitemap_hits),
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
        if tag in {"a", "img", "video", "source"}:
            url = attributes.get("href" if tag == "a" else "src")
            if url:
                self.urls.append(url)


# The generated page outline lives outside the article. Its links are an
# independent record of headings expected to survive HTML sanitization.
_TOC_ITEM = re.compile(r'<a\b[^>]*\sdata-toc-item="#([^"]+)"')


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
    toc_checked = 0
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
        if end >= 0:
            for item in _TOC_ITEM.finditer(html, end):
                key = (source, unquote(unescape(item[1])))
                references[key] += 1
                referring[key].add(source)
                toc_checked += 1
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
            "toc_checked": toc_checked,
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
