"""Historical publisher isolation and public output checks for the migrated Docs lane."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from urllib.parse import unquote, unquote_plus

from scripts.reader_baselines import Pin


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Publishers:
    released: Path | None
    candidate: Path
    provenance: dict[str, str]


def install(root: Path, lock: bytes | None, wheel: Path, baseline: Pin | None = None) -> Publishers:
    """Install two independent venvs from the reviewed lock.

    The released publisher keeps the lock as deployed. The candidate keeps the
    lock's dependencies too, except that installing the candidate wheel resolves
    Furatena's declared dependencies, so a dependency the candidate requires at a
    newer version (for example Chirp) is upgraded with it.
    """
    info = {"candidate": wheel.name, "candidate_sha256": digest(wheel.read_bytes())}
    root.mkdir()
    dependencies = root / "dependencies.txt"
    released = None
    if lock is not None:
        fingerprint = digest(lock)
        if baseline is None or fingerprint != baseline.lock_sha256:
            raise ValueError(f"Unreviewed site/publisher.txt SHA-256 {fingerprint}")
        version, sha = baseline.version, baseline.wheel_sha256
        pin = f"furatena=={version}"
        lines = lock.decode().splitlines()
        lines.remove(pin)
        dependencies.write_text("\n".join(lines) + "\n")
        requirements = root / "released.txt"
        requirements.write_text(f"{pin} --hash=sha256:{sha}\n")
        info.update(released=version, released_sha256=sha, lock_sha256=fingerprint)
        released = _venv(
            root / "released", dependencies, ["--require-hashes", "-r", str(requirements)]
        )
        subprocess.run(
            [
                released,
                "-I",
                "-c",
                "from importlib.metadata import version; "
                f"assert version('furatena') == {version!r}",
            ],
            check=True,
        )
    candidate = _venv(root / "candidate", dependencies, [str(wheel)], upgrade_requirements=True)
    return Publishers(released, candidate, info)


def _venv(
    path: Path,
    dependencies: Path,
    requirement: list[str],
    *,
    upgrade_requirements: bool = False,
) -> Path:
    subprocess.run(["uv", "venv", "--python", sys.executable, path], check=True)
    python = path / "bin/python"
    command = ["uv", "pip", "install", "--python", str(python), "--only-binary", ":all:"]
    locked = ["--no-deps"] if dependencies.exists() else []
    if dependencies.exists():
        subprocess.run([*command, *locked, "-r", str(dependencies)], check=True)
    # Resolving the requirement upgrades locked packages that no longer satisfy it;
    # packages it does not depend on stay at their locked versions.
    subprocess.run([*command, *([] if upgrade_requirements else locked), *requirement], check=True)
    subprocess.run(["uv", "pip", "check", "--python", python], check=True)
    return python


def shard(names: tuple[str, ...], selection: str) -> tuple[str, ...]:
    index, total = map(int, selection.split("/"))
    if not 1 <= index <= total <= len(names):
        raise ValueError(f"Invalid reader shard {selection}")
    return names[index - 1 :: total]


def _identity(root: Path, filename: str, field: str) -> set[tuple[str, str, str]]:
    records = json.loads((root / filename).read_bytes())[field]
    return {(r["node_id"], r["url"].split("#")[0], r["title"]) for r in records}


def _compare_discovery(before: str, after: str, titles: set[str]) -> str:
    """Allow only the retired built-in examples to become actual catalog queries."""
    example = re.compile(
        r'<a class="search-discovery__pill" href="(?P<path>/[^"?]*search)\?q=(?P<q>[^"&]+)"[^>]*>(?P<label>[^<]*)</a>'
    )
    previous = list(example.finditer(before))
    if [match["q"] for match in previous] != ["htmx", "installation", "streaming"]:
        return before
    current = list(example.finditer(after))
    if not current:
        raise AssertionError("The search discovery panel lost all of its example links.")
    for match in current:
        query = unquote_plus(unescape(match["q"]))
        if (
            match["path"] != previous[0]["path"]
            or query != unescape(match["label"])
            or query not in titles
        ):
            raise AssertionError(f"Search suggestion does not match a published title: {query}")
    # Only remove the generated examples from the comparison. Authored links
    # with these same URLs must still be present in the candidate.
    return example.sub("", before)


def _compare_markup(path: Path, before: str, after: str, *, version: str, moved: str = "") -> None:
    if (
        version in {"0.6.1", "0.6.2"}
        and 'data-reference-layout="python"' in after
        and "data-python=" in after
    ):
        # The symbol browser replaces the old outline. Still require all its
        # heading targets, and every link outside the retired navigation.
        before = re.sub(r'<aside id="toc-panel"[^>]*>.*?</aside>', "", before, flags=re.S)
    # Compare the generated HTML, including API members absent from the ToC.
    for label, pattern in (
        ("canonical", r'<link\b[^>]*\brel="canonical"[^>]*\bhref="([^"]+)"'),
        ("fragment", r'\sid="([^"]+)"'),
        ("link", r'<a\b[^>]*\shref="([^"]+)"'),
    ):
        old, new = (set(map(unescape, re.findall(pattern, text))) for text in (before, after))
        if version == "0.6.1" and label == "link" and path.parts[0] == "api":
            # Formerly exposed special members no longer get navigation entries.
            # Their destination IDs are checked unconditionally above.
            old = {
                x
                for x in old
                if not x.startswith("#")
                or not x.endswith(("__slots__", "__getattr__", "__dir__", "__test__"))
            }
        if moved and label in {"fragment", "link"}:
            # Sidebar ids and links that moved into the shared fragment still count.
            new = new | set(map(unescape, re.findall(pattern, moved)))
        if old - new or (label == "canonical" and new != old):
            raise AssertionError(f"{path}: changed {label} {sorted(old ^ new)[:4]}")


def _released_api(text: str, version: str) -> str:
    if version not in {"0.6.1", "0.6.2", "0.6.3"}:
        return text
    # Earlier publishers emitted a second code-formatted module title.
    title = text.splitlines()[0].removeprefix("# ")
    text = text.replace("\n# `" + title + "`\n", "", 1)
    if version != "0.6.1":
        return text
    # Only 0.6.1 ignored include_special for module functions and class assignments.
    return re.sub(
        r"^#{2,3} `[\w.]+\.(?:__getattr__|__dir__|__slots__|__test__)`(?:\n|\Z).*?(?=^#{1,3} |\Z)",
        "",
        text,
        flags=re.M | re.S,
    )


def _reference_additions(before: str, after: str) -> bool:
    """Match new constructor blocks and field lists that preserve the old descriptions."""
    from furatena.catalog.autodoc import _doc_fields

    lines = before.split("\n")
    upgraded: list[str] = []
    pos = 0
    while pos < len(lines):
        fields: list[str] = []
        end = _doc_fields(lines, pos, fields)
        if fields and "\n".join(fields) in after:
            upgraded.extend(fields)
            pos = end
        else:
            upgraded.append(lines[pos])
            pos += 1

    # Each addition must call the enclosing class. Preserve existing examples,
    # method signatures and all the surrounding prose verbatim.
    parts = re.split(r"(?=^## `[\w.]+`$)", after, flags=re.M)
    for i, part in enumerate(parts):
        title = re.match(r"## `([\w.]+)`\n", part)
        if title:
            name = re.escape(title[1].split(".")[-1])
            parts[i] = re.sub(
                rf"^(?P<fence>`{{3,}})python\n{name}\([^\n]*\)\n(?P=fence)(?:\n\n?|\Z)",
                "",
                part,
                count=1,
                flags=re.M,
            )
    return "\n".join(upgraded).strip() == "".join(parts).strip()


def _without_added_api_modules(text: str) -> str:
    """Drop a trailing generated Modules list from an API Markdown download."""
    return re.sub(
        r"\n## Modules\n\n(?:- \[[^\]\n]+\]\([^)\n]+\)\n?)+\Z",
        "",
        text,
    )


def _without_generated_fields(text: str) -> str:
    # Generated Python references now append field/parameter tables and a
    # return annotation. Keep prose, signatures and arbitrary tables intact.
    return re.sub(
        r"^(?:\| (?:Field|Parameter) \| Type \| Default \|\n"
        r"\| --- \| --- \| --- \|\n(?:\| `[^`\n]+` \| [^\n|]* \| [^\n|]* \|(?:\n|\Z))+\n?"
        r"|\*\*Returns\*\* [^\n]+(?:\n\n|\n?\Z))",
        "",
        text,
        flags=re.M,
    )


def _repair_legacy_fence_links(text: str, released: Path, candidate: Path | None) -> str:
    """Model the 0.6.11 fence toggle independently of the candidate renderer.

    After a short example fence inside a longer one, the old publisher
    could still be in code mode when prose resumed. Only restore the
    deployed prefix on simple links to existing pages in that interval.
    """
    if "````" not in text and "~~~~" not in text:
        return text
    base = json.loads((released / "export.manifest.json").read_bytes())["base_path"].rstrip("/")
    if not base or not base.startswith("/"):
        return text

    def scope(match: re.Match[str]) -> str:
        url, fragment = match.groups()
        if url.startswith(base + "/") or ".." in url.split("/"):
            return match[0]
        page = Path(url[1:]) / "index.html"
        if not (released / page).is_file():
            return match[0]
        if fragment:
            if candidate is None or not (candidate / page).is_file():
                return match[0]
            anchor = f' id="{fragment[1:]}"'
            if any(anchor not in (root / page).read_text() for root in (released, candidate)):
                return match[0]
        return f"]({base}{url}{fragment or ''})"

    legacy = ""
    fence = ""
    lines = []
    for line in text.splitlines(keepends=True):
        marker = re.match(r"[ \t]*(`{3,}|~{3,})(.*)", line)
        if marker:
            run, rest = marker.groups()
            legacy = "" if legacy == run[:3] else run[:3]
            if not fence:
                fence = run
            elif run.startswith(fence) and not rest.strip():
                fence = ""
        elif legacy and not fence and "`" not in line:
            line = re.sub(r"\]\((/[\w.-]+(?:/[\w.-]+)*/?)(#[\w-]+)?\)", scope, line)
        lines.append(line)
    return "".join(lines)


def _legacy_wiki_examples(path: Path, text: str, released: Path, candidate: Path) -> str:
    """Reconstruct historical substitutions only for literal code in both exports."""
    if "[[" not in text:
        return text
    page = path.parent if path.name in {"index.txt", "index.md"} else path.with_suffix("")
    if not page.name:
        return text
    # Only the historical reader fixture has an independently pinned source.
    source = released.parent.parent / "site/content" / page.with_suffix(".md")
    if not source.is_file() or source.is_symlink():
        return text
    authored = source.read_text()

    def examples(root: Path) -> set[str]:
        html = root / page / "index.html"
        if not html.is_file():
            return set()
        return {
            unescape(re.sub(r'</span>|<span class="syntax-[\w-]+">', "", line))
            for block in re.findall(r"<code(?:\s[^>]*)?>(.*?)</code>", html.read_text(), re.S)
            for line in block.splitlines()
        }

    old_code, new_code = examples(released), examples(candidate)

    def historical(match: re.Match[str]) -> str:
        target, fragment, label = match.groups()
        slug = target if target.startswith("docs/") else "docs/" + target
        title = label or target.split("/")[-1].replace("-", " ").title()
        return f"[{title}](/{slug}/{fragment or ''})"

    result = text
    for line in new_code:
        if "[[" not in line or line not in authored or text.count(line) != 1:
            continue
        previous = re.sub(r"\[\[([\w/\[, .-]+)(#[\w-]+)?(?:\|([^\]\n]+))?\]\]", historical, line)
        if previous in old_code:
            result = result.replace(line, previous, 1)
    return result


def _compare_download(
    path: Path,
    before: str,
    after: str,
    *,
    version: str,
    released: Path | None = None,
    candidate: Path | None = None,
) -> None:
    if before == after:
        return
    if (
        version in {"0.6.11", "0.7.0"}
        and (path.suffix == ".md" or path.name == "index.txt")
        and released is not None
    ):
        if candidate is not None:
            after = _legacy_wiki_examples(path, after, released, candidate)
        if version == "0.6.11":
            before = _repair_legacy_fence_links(before, released, candidate)
        if before == after:
            return
    if path.parts[0] == "api":
        before = _released_api(before, version)
        if version in {"0.6.1", "0.6.2"}:
            after = _without_generated_fields(after)
        if version == "0.6.1":
            # 0.6.2 already includes positional-only arguments and keyword-only separators.
            after = re.sub(r"^((?:async )?def \w+\().+?, /(?:, |(?=\)))", r"\1", after, flags=re.M)
            after = re.sub(r"^((?:async )?def \w+\(.*?)\*, ", r"\1", after, flags=re.M)
        if before.strip() == after.strip() or _reference_additions(before, after):
            return
        if (
            "## Modules" not in before
            and _without_added_api_modules(after).strip() == before.strip()
        ):
            return
    raise AssertionError(f"{path}: changed downloadable content")


def _is_nav_fragment_path(path: Path) -> bool:
    return len(path.parts) > 1 and path.parts[0] == "_nav"


def _is_reader_fragment_route(route: dict) -> bool:
    path = route.get("path")
    if isinstance(path, str) and path.startswith("/_nav/"):
        return True
    return (
        path == "/_backlinks/{lang}/{rest:path}"
        and route.get("methods") == ["GET"]
        and route.get("handler") == "backlinks_fragment"
        and route.get("response_contract") == "html-document"
    )


def _routes_without_added_fragments(old_data: object, new_data: object) -> object:
    """Allow new sidebar routes and the read-only full backlink list endpoint."""
    if not (isinstance(old_data, dict) and isinstance(new_data, dict)):
        return new_data
    old_routes, new_routes = old_data.get("routes"), new_data.get("routes")
    if not (isinstance(old_routes, list) and isinstance(new_routes, list)):
        return new_data
    paths = {r.get("path") for r in old_routes if isinstance(r, dict)}
    kept = []
    for route in new_routes:
        if (
            isinstance(route, dict)
            and route.get("path") not in paths
            and _is_reader_fragment_route(route)
        ):
            paths.add(route["path"])
            continue
        kept.append(route)
    dropped = len(new_routes) - len(kept)
    if not dropped:
        return new_data
    result = dict(new_data)
    result["routes"] = kept
    count = new_data.get("route_count")
    if isinstance(count, int) and count == len(new_routes):
        result["route_count"] = count - dropped
    return result


_NAV_SRC = re.compile(r'\sdata-fura-nav-src="([^"]+)"')


def _nav_fragment_markup(root: Path, page: str) -> str:
    """Sidebar fragments a candidate page loads client-side, if it externalizes its nav."""
    parts = []
    resolved_root = root.resolve()
    for src in _NAV_SRC.findall(page):
        target = unquote(src.split("#")[0].split("?")[0])
        # The src is site-absolute and may sit under a deployment base path.
        index = target.find("/_nav/")
        if index < 0 or "://" in target:
            continue
        file = (resolved_root / target[index + 1 :]).resolve()
        if file.is_relative_to(resolved_root) and file.is_file():
            parts.append(file.read_text())
    return "\n".join(parts)


def _markdown_discovery_links(
    released: Path, candidate: Path
) -> tuple[dict[Path, tuple[str, str]], dict[str, str]]:
    """Prove an explicit download already belonged to the same published page."""
    manifest = released / "export.manifest.json"
    if not manifest.is_file():
        return {}, {}
    data = json.loads(manifest.read_bytes())
    base = data["base_path"].rstrip("/") + "/"
    site = data["site_url"].rstrip("/")
    anchors, bullets = {}, {}
    for page in json.loads((released / "catalog.json").read_bytes())["pages"]:
        url = page["url"].rstrip("/")
        if not url.startswith(base):
            continue
        relative = Path(url.removeprefix(base))
        if relative.is_absolute() or ".." in relative.parts:
            continue
        if relative.name != "index" and "." not in relative.name:
            continue
        html = relative / "index.html"
        explicit = relative / "index.md"
        if not all(
            (root / p).is_file() for root in (released, candidate) for p in (html, explicit)
        ):
            continue
        content = (released / explicit).read_bytes()
        updated = (candidate / explicit).read_bytes()
        if not content or not updated:
            continue
        if content != updated and not (
            relative.parts[0] == "api"
            and relative.name == "index"
            and _reference_additions(content.decode(), updated.decode())
        ):
            continue
        # The short name for an index child actually points at its parent.
        if relative.name != "index":
            short = Path(f"{relative}.md")
            if not all(
                (root / short).is_file() and (root / short).read_bytes() == content
                for root in (released, candidate)
            ):
                continue
        link = f"- [{page['title']}]({url}"
        bullets[f"{link}.md)"] = f"{link}/index.md)"
        prefix = f'<a href="{site}/{relative}'
        suffix = '" hx-boost="false">clean Markdown</a>'
        anchors[html] = (f"{prefix}.md{suffix}", f"{prefix}/index.md{suffix}")
    return anchors, bullets


def _explicit_download(before: str, after: str, links: tuple[str, str]) -> str:
    old, new = links
    start = '<aside id="fura-agent-discovery" hidden>'
    head, marker, tail = before.partition(start)
    aside, end, rest = tail.partition("</aside>")
    if marker and end and new in after.partition(start)[2].partition("</aside>")[0]:
        return head + marker + aside.replace(old, new, 1) + end + rest
    return before


def compare_exports(released: Path, candidate: Path, *, version: str) -> dict[str, int]:
    """No route, page, search member, authored download or deep link can disappear."""
    totals = {}
    search_titles: set[str] = set()
    for filename, field in (
        ("catalog.json", "pages"),
        ("search.json", "entries"),
        ("semantic.json", "chunks"),
    ):
        old, new = (_identity(root, filename, field) for root in (released, candidate))
        if not old or old != new:
            raise AssertionError(f"{filename}: changed membership {sorted(old ^ new)[:3]}")
        totals[filename] = len(old)
        if filename == "search.json":
            search_titles = {title for _, _, title in new}
    for filename in ("routes.json", "catalog.json"):
        old_data, new_data = (
            json.loads((root / filename).read_bytes()) for root in (released, candidate)
        )
        if filename == "catalog.json":
            old_data, new_data = old_data["edges"], new_data["edges"]
        if filename == "routes.json":
            new_data = _routes_without_added_fragments(old_data, new_data)
        if old_data != new_data:
            raise AssertionError(f"{filename}: changed routes or graph edges")
    anchors, bullets = _markdown_discovery_links(released, candidate)
    for ext in ("html", "md", "txt", "pdf"):
        old_paths, new_paths = (
            {p.relative_to(root) for p in root.rglob(f"*.{ext}")} for root in (released, candidate)
        )
        added = new_paths - old_paths
        removed = old_paths - new_paths
        unexpected_added = (
            {
                path
                for path in added
                if not _is_nav_fragment_path(path)
                and path.as_posix()
                not in {
                    "docs-theme/local/examples/runner.html",
                    "docs-theme/local/examples/oauth.html",
                }
            }
            if ext == "html"
            else added
        )
        if removed or unexpected_added or (ext != "pdf" and not old_paths):
            raise AssertionError(f"Changed {ext} paths {sorted(removed | unexpected_added)[:4]}")
        totals[ext] = len(old_paths)
        for path in sorted(old_paths):
            if ext == "pdf" or path == Path("llms-full.txt"):
                if not (candidate / path).stat().st_size:
                    raise AssertionError(f"{path}: empty download")
                continue
            before, after = ((root / path).read_text() for root in (released, candidate))
            if ext == "html":
                if path in anchors:
                    before = _explicit_download(before, after, anchors[path])
                if path == Path("search/index.html"):
                    before = _compare_discovery(before, after, search_titles)
                _compare_markup(
                    path,
                    before,
                    after,
                    version=version,
                    moved=_nav_fragment_markup(candidate, after),
                )
            else:
                if path.parent == Path("llms") and ext == "txt" and before != after:
                    before = re.sub(
                        r"^- \[.*?\]\(/[^)\n]+\.md\)",
                        lambda m: bullets.get(m[0], m[0]),
                        before,
                        flags=re.M,
                    )
                _compare_download(
                    path, before, after, version=version, released=released, candidate=candidate
                )
    return totals
