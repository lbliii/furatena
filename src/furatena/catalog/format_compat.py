"""Compatibility diagnostics for non-canonical source formats."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from patitas.lexer import Lexer
from patitas.tokens import TokenType

_JSX_SELF_CLOSING = re.compile(r"<([A-Z][A-Za-z0-9_]*)\b([^>]*?)/>")
_JSX_BLOCK = re.compile(r"<([A-Z][A-Za-z0-9_]*)\b([^>]*)>.*?</\1>", re.DOTALL)
_RST_DIRECTIVE = re.compile(r"^(?P<indent>\s*)\.\.\s+(?P<name>[A-Za-z][\w-]*)::", re.MULTILINE)
_RST_ROLE = re.compile(r":(?P<name>(?:[A-Za-z][\w-]*:)?[A-Za-z][\w-]*):`(?P<target>[^`]+)`")
_RST_ADMONITIONS = frozenset(
    {
        "admonition",
        "attention",
        "caution",
        "danger",
        "error",
        "hint",
        "important",
        "note",
        "tip",
        "warning",
    }
)


@dataclass(frozen=True, slots=True)
class FormatCompatibilityFinding:
    """One source-format compatibility observation."""

    severity: Literal["info", "warning"]
    source_path: str
    line: int | None
    construct: str
    behavior: str
    next_action: str

    def message(self) -> str:
        location = self.source_path if self.line is None else f"{self.source_path}:{self.line}"
        return f"{location}: {self.construct}: {self.behavior}; {self.next_action}"


def mdx_compatibility_findings(
    source: str,
    *,
    source_path: str,
    known_directives: frozenset[str],
) -> tuple[FormatCompatibilityFinding, ...]:
    """Report JSX components that are mapped or unsupported by MDX lowering."""
    findings: list[FormatCompatibilityFinding] = []
    seen: set[tuple[int, str]] = set()
    for match in sorted(
        [*_JSX_BLOCK.finditer(source), *_JSX_SELF_CLOSING.finditer(source)],
        key=lambda item: item.start(),
    ):
        name = match.group(1)
        key = (match.start(), name)
        if key in seen:
            continue
        seen.add(key)
        lowered = name.lower()
        if lowered in known_directives:
            findings.append(
                FormatCompatibilityFinding(
                    severity="info",
                    source_path=source_path,
                    line=_line_for_offset(source, match.start()),
                    construct=f"MDX JSX component <{name}>",
                    behavior=f"mapped to Patitas directive '{lowered}'",
                    next_action="Verify the rendered directive matches the original component.",
                )
            )
        else:
            findings.append(
                FormatCompatibilityFinding(
                    severity="warning",
                    source_path=source_path,
                    line=_line_for_offset(source, match.start()),
                    construct=f"MDX JSX component <{name}>",
                    behavior="lowered to an unregistered Patitas directive",
                    next_action="Add a directive mapping or manually port this component before migration.",
                )
            )
    return tuple(findings)


def rst_compatibility_findings(
    source: str,
    *,
    source_path: str,
) -> tuple[FormatCompatibilityFinding, ...]:
    """Report RST roles/directives and their adapter behavior."""
    findings: list[FormatCompatibilityFinding] = []
    for match in _RST_DIRECTIVE.finditer(source):
        name = match.group("name")
        lowered = name.lower()
        if lowered in _RST_ADMONITIONS:
            findings.append(
                FormatCompatibilityFinding(
                    severity="info",
                    source_path=source_path,
                    line=_line_for_offset(source, match.start()),
                    construct=f"RST directive '.. {name}::'",
                    behavior="mapped to Content IR as an admonition directive",
                    next_action="Verify admonition styling in the rendered page.",
                )
            )
        else:
            findings.append(
                FormatCompatibilityFinding(
                    severity="warning",
                    source_path=source_path,
                    line=_line_for_offset(source, match.start()),
                    construct=f"RST directive '.. {name}::'",
                    behavior="rendered by docutils HTML but not mapped to a Furatena directive contract",
                    next_action="Add an adapter mapping or replace with a supported Furatena directive.",
                )
            )
    for match in _RST_ROLE.finditer(source):
        name = match.group("name")
        target = match.group("target").strip()
        findings.append(
            FormatCompatibilityFinding(
                severity="warning",
                source_path=source_path,
                line=_line_for_offset(source, match.start()),
                construct=f"RST role ':{name}:'",
                behavior=f"preserved as docutils text/link output; target '{target}' is not resolved through Furatena inventories",
                next_action="Convert to a Furatena reference role or add an inventory-backed adapter mapping.",
            )
        )
    return tuple(findings)


# Keep the adapter and its diagnostics on the same source boundaries.
_MYST_FENCE_DIRECTIVE = re.compile(
    r"^(?:`{3,}|~{3,})\{(?P<name>[A-Za-z][\w-]*)\}(?P<argument>[^\r\n]*)", re.MULTILINE
)
_QUOTED_FENCE = re.compile(r"^(?: {0,3}>)+[ \t]? {0,3}(`{3,}|~{3,})([^\r\n]*)", re.MULTILINE)
_BACKTICKS = re.compile(r"`+")
_MARKUP = re.compile(
    r"\\[\\{`]|(?P<ticks>`+)"
    r"|\{(?P<role>[A-Za-z][\w-]*)\}`(?P<target>[^`]+)`"
    r"|^:{3,}\{(?P<directive>[A-Za-z][\w-]*)\}"
    r"|^ {0,3}:::(?P<legacy>note|tip)\[(?P<title>[^\r\n]*)\][ \t]*\r?$",
    re.MULTILINE,
)
_BOUNDARIES = frozenset(
    {
        TokenType.FENCED_CODE_START,
        TokenType.FENCED_CODE_CONTENT,
        TokenType.FENCED_CODE_END,
        TokenType.INDENTED_CODE,
        TokenType.HTML_BLOCK,
        TokenType.BLANK_LINE,
        TokenType.EOF,
    }
)


def split_myst_role_target(raw: str) -> tuple[str, str]:
    match = re.fullmatch(r"(?P<label>.+?)\s*<(?P<target>[^>]+)>", raw)
    if match:
        return match.group("label").strip(), match.group("target").strip()
    return raw, raw


def lower_myst_fences(source: str) -> str:
    """Change only paired directive delimiters, retaining line numbers and literal fences."""
    if "`{" not in source and "~{" not in source:
        return source
    parts: list[str] = []
    cursor = 0
    opening = None
    for token in Lexer(source).tokenize():
        if token.type == TokenType.FENCED_CODE_START:
            opening = _MYST_FENCE_DIRECTIVE.match(source, token.location.offset)
        elif token.type == TokenType.FENCED_CODE_END and opening is not None:
            argument = opening["argument"].strip()
            parts.append(source[cursor : opening.start()])
            parts.append(f":::{{{opening['name']}}}" + (f" {argument}" if argument else ""))
            parts.append(source[opening.end() : token.location.offset])
            parts.append(":::")
            cursor = token.location.offset
            while cursor < len(source) and source[cursor] not in "\r\n":
                cursor += 1
            opening = None
    parts.append(source[cursor:])
    return "".join(parts)


def _inline_markup(
    source: str, start: int, end: int, pattern: re.Pattern[str]
) -> Iterator[re.Match[str]]:
    """Skip escapes and code spans. A run without an equal-width closer stays literal."""
    # Index runs once so unmatched openers never rescan the rest of the paragraph.
    closers: dict[int, list[int]] = {}
    pos = start
    while match := pattern.search(source, pos, end):
        pos = match.end()
        if ticks := match["ticks"]:
            if not closers:
                for run in _BACKTICKS.finditer(source, start, end):
                    closers.setdefault(len(run[0]), []).append(run.end())
            ends = closers.get(len(ticks), [])
            i = bisect_right(ends, pos)
            if i < len(ends):
                pos = ends[i]
        elif match.lastgroup is not None:
            yield match


def markdown_markup(source: str) -> Iterator[re.Match[str]]:
    """Yield roles and directive markers in prose, using Patitas for block boundaries."""
    yield from _prose_matches(source, _MARKUP)


_WIKILINK = re.compile(
    r"\\[\\`\[]|(?P<ticks>`+)"
    r"|\[\[(?:(?P<mount>[^:?#\]|\r\n]+):)?(?P<target>[^|\]\r\n]+)(?:\|(?P<label>[^\]]+))?\]\]"
)


def markdown_wikilinks(source: str) -> Iterator[re.Match[str]]:
    """Only prose can create a documentation link, never code examples."""
    if "[[" in source:
        yield from _prose_matches(source, _WIKILINK)


def _prose_matches(source: str, pattern: re.Pattern[str]) -> Iterator[re.Match[str]]:
    start = 0
    quoted = ""
    quote_line = 0
    for token in Lexer(source).tokenize():
        loc = token.location
        # Patitas tokenizes a quote's body separately. At this level both of
        # its fence delimiters arrive as starts, with prose tokens in between.
        if token.type == TokenType.BLOCK_QUOTE_MARKER:
            quote_line = loc.lineno
            continue
        if quoted and loc.lineno != quote_line:
            quoted = ""
        if token.type == TokenType.FENCED_CODE_START and loc.lineno == quote_line:
            fence = _QUOTED_FENCE.match(source, loc.offset)
            if fence and not quoted:
                quoted = fence[1]
            elif fence and fence[1].startswith(quoted) and not fence[2].strip():
                quoted = ""
        if quoted or token.type in _BOUNDARIES:
            if loc.offset > start:
                yield from _inline_markup(source, start, loc.offset, pattern)
            start = loc.end_offset


def legacy_callout_findings(
    source: str, *, source_path: str
) -> Iterator[FormatCompatibilityFinding]:
    """Suggest the supported opener without rewriting authors' Markdown."""
    if ":::note[" not in source and ":::tip[" not in source:
        return
    for match in markdown_markup(source):
        if name := match["legacy"]:
            replacement = f":::{{{name}}} {match['title']}".rstrip()
            yield FormatCompatibilityFinding(
                severity="warning",
                source_path=source_path,
                line=_line_for_offset(source, match.start()),
                construct=f"legacy {name} callout",
                behavior="the opening marker renders as text",
                next_action=f"Replace the opening line with '{replacement}'.",
            )


def myst_compatibility_findings(
    source: str,
    *,
    source_path: str,
    known_directives: frozenset[str],
) -> tuple[FormatCompatibilityFinding, ...]:
    """Report MyST roles/directives and their adapter behavior."""
    findings: list[FormatCompatibilityFinding] = []
    source = lower_myst_fences(source)
    for match in markdown_markup(source):
        if name := match["directive"]:
            lowered = name.lower()
            known = lowered in known_directives
            findings.append(
                FormatCompatibilityFinding(
                    severity="info" if known else "warning",
                    source_path=source_path,
                    line=_line_for_offset(source, match.start()),
                    construct=f"MyST directive '{{{name}}}'",
                    behavior=(
                        f"lowered to Patitas directive '{lowered}'"
                        if known
                        else "not registered as a Furatena directive"
                    ),
                    next_action=(
                        "Verify the rendered directive matches the source MyST page."
                        if known
                        else "Add a directive mapping or replace it with supported Patitas markdown."
                    ),
                )
            )
            continue
        name = match["role"]
        if not name:
            continue
        lowered = name.lower()
        target = match.group("target").strip()
        if lowered in {"ref", "doc"}:
            findings.append(
                FormatCompatibilityFinding(
                    severity="info",
                    source_path=source_path,
                    line=_line_for_offset(source, match.start()),
                    construct=f"MyST role '{{{name}}}'",
                    behavior="lowered to a markdown link and included in Content IR links",
                    next_action="Verify the resolved target is valid in fura check.",
                )
            )
        else:
            findings.append(
                FormatCompatibilityFinding(
                    severity="warning",
                    source_path=source_path,
                    line=_line_for_offset(source, match.start()),
                    construct=f"MyST role '{{{name}}}'",
                    behavior=f"preserved as Patitas role output; target '{target}' is not mapped to Content IR",
                    next_action="Convert to a supported MyST ref/doc role or add a role mapping.",
                )
            )
    return tuple(findings)


def warning_messages(findings: tuple[FormatCompatibilityFinding, ...]) -> list[str]:
    """Return check-compatible warning strings for warning-level findings."""
    return [finding.message() for finding in findings if finding.severity == "warning"]


def _line_for_offset(source: str, offset: int) -> int:
    return source.count("\n", 0, offset) + 1
