"""Server-side code block chrome — chirp-theme wrapper + copy affordance."""

from __future__ import annotations

import re
from contextvars import ContextVar
from html import unescape

from furatena.catalog.directives.kida_render import render_code_block, trusted_renderer_html

# Historical shards store inert HTML. Nested code renderers share this
# render-local choice, without changing the cached Markdown engine.
inert_code_blocks: ContextVar[bool] = ContextVar("inert_code_blocks", default=False)

# Rosettes blocks whose body is a bare <pre> (not yet wrapped).
_ROSETTES_BARE_PRE = re.compile(
    r'<div class="rosettes"(?P<attrs>[^>]*)>\s*(?P<body><pre.*?</pre>)\s*</div>',
    re.IGNORECASE | re.DOTALL,
)
_PRE_BLOCK = re.compile(r"(<pre.*?</pre>)", re.DOTALL)
_LANG_ATTR = re.compile(r"""data-language=["']([^"']+)["']""", re.IGNORECASE)


def _language_label(raw: str) -> str:
    return raw.strip().replace("-", " ").upper()


def wrap_code_block(body: str, *, language: str = "", rosettes: bool = False) -> str:
    """Wrap highlighted ``<pre>`` markup with theme code-block chrome."""
    if not body.strip() or "code-block-wrapper" in body:
        return body
    pre_match = _PRE_BLOCK.search(body)
    if not pre_match:
        return body
    return _wrap_pre(pre_match.group(1), language, rosettes)


def _wrap_pre(pre: str, language: str, rosettes: bool) -> str:
    example = ""
    if language.strip().lower() in {"python", "py"}:
        from furatena.catalog.docs_contracts import python_example_runtime

        # Rosettes escapes source text before wrapping tokens in spans.
        example = python_example_runtime(unescape(re.sub(r"<[^>]*>", "", pre)))
    return render_code_block(
        example=example,
        body=trusted_renderer_html(pre),
        language=_language_label(language),
        rosettes=rosettes,
        show_copy=not inert_code_blocks.get(),
    )


def wrap_highlighted_html(html: str) -> str:
    """Apply code-block wrappers to Rosettes output that is not yet wrapped."""
    if not html:
        return html

    def _replace(match: re.Match[str]) -> str:
        attrs = match.group("attrs")
        body = match.group("body")
        if "code-block-wrapper" in body:
            return match.group(0)
        lang_match = _LANG_ATTR.search(attrs)
        language = lang_match.group(1) if lang_match else ""
        # The outer match already isolated the complete pre element.
        # Retain the original case-sensitive behavior for raw author HTML.
        if (
            body.startswith("<pre")
            and body.endswith("</pre>")
            and body.find("</pre>") == len(body) - 6
        ):
            wrapped = _wrap_pre(body, language, True)
        else:
            wrapped = wrap_code_block(body, language=language, rosettes=True)
        return f'<div class="rosettes"{attrs}>{wrapped}</div>'

    return _ROSETTES_BARE_PRE.sub(_replace, html)


def wrap_doc_html(html: str) -> str:
    """Post-process rendered doc bodies with code-block chrome."""
    from furatena.catalog.diagrams import transform_mermaid_fences

    return wrap_highlighted_html(transform_mermaid_fences(html))
