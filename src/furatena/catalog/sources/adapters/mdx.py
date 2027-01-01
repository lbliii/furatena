"""MDX documentation adapter (JSX-aware markdown)."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from furatena.catalog.models import ContentDirective, ContentIR
from furatena.catalog.render import DocsRenderer
from furatena.catalog.sources.adapters.markdown import PatitasMarkdownAdapter
from furatena.catalog.sources.types import AdaptedContent, PageSource

_JSX_SELF_CLOSING = re.compile(
    r"<([A-Z][A-Za-z0-9]*)\s([^>]*?)/>",
)
_JSX_BLOCK = re.compile(
    r"<([A-Z][A-Z_a-z0-9]*)\b([^>]*)>(.*?)</\1>",
    re.DOTALL,
)


def _jsx_attrs(raw: str) -> dict[str, str]:
    options: dict[str, str] = {}
    for match in re.finditer(
        r'([A-Za-z_:][\w:-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|(\{[^}]+\}))', raw
    ):
        key = match.group(1)
        value = match.group(2) or match.group(3) or match.group(4) or ""
        options[key] = value.strip()
    return options


def _line_for_match(source: str, match: re.Match[str]) -> int:
    return source.count("\n", 0, match.start()) + 1


_LIST_ITEM = re.compile(r" {0,3}(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)")


def _literal_ranges(source: str) -> list[tuple[int, int]]:
    """Ranges of fenced, indented and inline code, which MDX lowering must leave alone."""
    ranges: list[tuple[int, int]] = []
    lines = source.splitlines(keepends=True)
    offset = 0
    fence: tuple[str, int] | None = None
    fence_start = 0
    # Indented code can only start where a new block can start: after a blank
    # line (or the start of the file) and outside a list, whose items may hold
    # content indented by four or more spaces.
    block_start = True
    in_list = False
    in_indented_code = False
    for line in lines:
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        blank = not line.strip()
        if fence is None:
            marker = None
            if indent <= 3 and (stripped.startswith("```") or stripped.startswith("~~~")):
                char = stripped[0]
                n = len(stripped) - len(stripped.lstrip(char))
                if n >= 3:
                    marker = (char, n)
            if marker is not None:
                fence = marker
                fence_start = offset
                in_indented_code = False
            elif blank:
                if in_indented_code:
                    ranges.append((offset, offset + len(line)))
            elif (indent >= 4 or line.startswith("\t")) and (
                in_indented_code or (block_start and not in_list)
            ):
                ranges.append((offset, offset + len(line)))
                in_indented_code = True
            else:
                in_indented_code = False
                if _LIST_ITEM.match(line):
                    in_list = True
                elif indent < 4 and not line.startswith("\t"):
                    in_list = False
            if not blank:
                block_start = False
            elif not in_indented_code:
                block_start = True
        else:
            char, n = fence
            if (
                indent <= 3
                and stripped.startswith(char * n)
                and stripped.strip() == char * len(stripped.strip())
                and len(stripped.strip()) >= n
            ):
                ranges.append((fence_start, offset + len(line)))
                fence = None
                block_start = False
        offset += len(line)
    if fence is not None:
        ranges.append((fence_start, len(source)))
    # Inline code spans outside block literals.
    i = 0
    while True:
        start = source.find("`", i)
        if start < 0:
            break
        if any(a <= start < b for a, b in ranges):
            i = start + 1
            continue
        n = 1
        while start + n < len(source) and source[start + n] == "`":
            n += 1
        close = source.find("`" * n, start + n)
        if close < 0 or "\n\n" in source[start:close]:
            i = start + n
            continue
        ranges.append((start, close + n))
        i = close + n
    ranges.sort()
    return ranges


def _in_literal(pos: int, ranges: list[tuple[int, int]]) -> bool:
    return any(a <= pos < b for a, b in ranges)


def _scan_tag(source: str, pos: int) -> tuple[str, str, int, bool] | None:
    """Read a JSX tag at pos. Returns name, raw attrs, end offset, self_closing."""
    if pos >= len(source) or source[pos] != "<":
        return None
    i = pos + 1
    if i < len(source) and source[i] == "/":
        return None
    if i >= len(source) or not source[i].isupper():
        return None
    j = i + 1
    while j < len(source) and (source[j].isalnum() or source[j] == "_"):
        j += 1
    name = source[i:j]
    quote = ""
    braces = 0
    k = j
    while k < len(source):
        ch = source[k]
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "{":
            braces += 1
        elif ch == "}" and braces:
            braces -= 1
        elif ch == ">" and braces == 0:
            raw = source[j:k]
            self_closing = raw.rstrip().endswith("/")
            if self_closing:
                raw = raw.rstrip()[:-1]
            return name, raw, k + 1, self_closing
        elif ch == "<":
            return None
        k += 1
    return None


def _find_close(
    source: str, name: str, start: int, ranges: list[tuple[int, int]]
) -> tuple[int, int] | None:
    depth = 1
    i = start
    open_pat = "<" + name
    close_pat = "</" + name
    while i < len(source):
        if _in_literal(i, ranges):
            i += 1
            continue
        if source.startswith(close_pat, i):
            end = i + len(close_pat)
            if end < len(source) and source[end] == ">":
                depth -= 1
                if depth == 0:
                    return i, end + 1
                i = end + 1
                continue
        if source.startswith(open_pat, i):
            tag = _scan_tag(source, i)
            if tag and tag[0] == name and not tag[3]:
                depth += 1
                i = tag[2]
                continue
        i += 1
    return None


def _lower_region(source: str, ranges: list[tuple[int, int]], base: int = 0) -> str:
    out: list[str] = []
    i = 0
    while i < len(source):
        if source[i] == "<" and not _in_literal(base + i, ranges):
            tag = _scan_tag(source, i)
            if tag is not None:
                name, raw, end, self_closing = tag
                options = _jsx_attrs(raw)
                option_lines = "\n".join(f":{key}: {value}" for key, value in options.items())
                block = f":::{{{name.lower()}}}"
                if option_lines:
                    block = f"{block}\n{option_lines}"
                if self_closing:
                    out.append(f"{block}\n:::")
                    i = end
                    continue
                close = _find_close(source, name, end, ranges)
                if close is not None:
                    inner = _lower_region(source[end : close[0]], ranges, base + end).strip()
                    out.append(f"{block}\n{inner}\n:::")
                    i = close[1]
                    continue
        out.append(source[i])
        i += 1
    return "".join(out)


def mdx_to_markdown(source: str) -> str:
    """Lower JSX components into MyST-style extension blocks for Patitas."""
    return _lower_region(source, _literal_ranges(source))


class MdxAdapter:
    """Adapt MDX by lowering JSX to markdown extension blocks."""

    content_format = "mdx"

    def __init__(self, renderer: DocsRenderer | None = None) -> None:
        self._markdown = PatitasMarkdownAdapter(renderer=renderer)

    def parse(self, body: str) -> tuple[object | None, ContentIR | None]:
        return self._markdown.parse(mdx_to_markdown(body))

    def parse_incremental(
        self,
        body: str,
        previous: object | None,
        *,
        previous_body: str = "",
    ) -> tuple[object | None, ContentIR | None]:
        return self._markdown.parse_incremental(
            mdx_to_markdown(body),
            previous,
            previous_body=mdx_to_markdown(previous_body) if previous_body else "",
        )

    def invalidation_regions(self, old: object | None, new: object | None) -> set[str]:
        return set(self._markdown.invalidation_regions(old, new))

    def adapt(
        self,
        source: PageSource,
        *,
        stubs,
        render_markdown: Callable[..., str],
        get_backlinks: Callable[[str], list[dict[str, str]]],
        content_root: Path,
        include_stack: set[str] | None = None,
        include_depth: int = 0,
        document: object | None = None,
        mount: str | None = None,
    ) -> AdaptedContent:
        lowered = mdx_to_markdown(source.body)
        lowered_source = PageSource(
            path=source.path,
            content_format="patitas-markdown",
            meta=source.meta,
            body=lowered,
            source_path=source.source_path,
            url=source.url,
            slug=source.slug,
        )
        adapted = self._markdown.adapt(
            lowered_source,
            stubs=stubs,
            render_markdown=render_markdown,
            get_backlinks=get_backlinks,
            content_root=content_root,
            include_stack=include_stack,
            include_depth=include_depth,
            document=document,
            mount=mount,
        )
        return AdaptedContent(
            body_html=adapted.body_html,
            content_ir=self._with_mdx_extensions(adapted.content_ir, source.body),
            toc=adapted.toc,
            body_text=adapted.body_text,
            sections=adapted.sections,
            native_ast=adapted.native_ast,
            native_document=adapted.native_document,
        )

    def _with_mdx_extensions(self, content_ir: ContentIR | None, raw: str) -> ContentIR | None:
        if content_ir is None:
            return None
        jsx_extensions = []
        literals = _literal_ranges(raw)
        present = {directive.name for directive in content_ir.directives}
        for pattern in (_JSX_BLOCK, _JSX_SELF_CLOSING):
            for match in pattern.finditer(raw):
                if _in_literal(match.start(), literals):
                    continue
                # Lowering already records the directive under its lowercase name.
                if match.group(1).lower() in present:
                    continue
                jsx_extensions.append(
                    ContentDirective(
                        name=match.group(1),
                        options=_jsx_attrs(match.group(2) or ""),
                        line=_line_for_match(raw, match),
                    )
                )
        if not jsx_extensions:
            return content_ir
        merged = tuple(content_ir.directives) + tuple(jsx_extensions)
        return ContentIR(
            headings=content_ir.headings,
            links=content_ir.links,
            directives=merged,
        )
