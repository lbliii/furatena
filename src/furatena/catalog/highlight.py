"""Syntax-highlight code blocks via Patitas/Rosettes."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from kida.template import Markup

from furatena.catalog.code_blocks import wrap_highlighted_html
from furatena.catalog.safe_html import sanitize_rendered_html


@lru_cache(maxsize=1)
def _markdown():
    from patitas import Markdown

    return Markdown(plugins=[], highlight=True)


def highlight_code_block(language: str, code: str) -> str:
    """Render a fenced code block to highlighted HTML with theme chrome."""
    lang = language.strip() or "text"
    source = f"```{lang}\n{code.rstrip()}\n```"
    return wrap_highlighted_html(str(_markdown()(source)).strip())


def response_examples(fields: list[dict[str, Any]]) -> list[tuple[str, Markup]]:
    """Highlight each response variant from the reader's public field projection."""
    from rosettes import highlight

    def sample(field: dict[str, Any]) -> Any:
        if raw := field.get("example_json"):
            return json.loads(raw)
        children = {child["name"]: sample(child) for child in field.get("children", ())}
        return {
            "integer": 0,
            "number": 0,
            "boolean": False,
            "array": [children] if children else [],
            "object": children,
            "string": "string",
        }.get(field["type"])

    variants: dict[str, dict[str, Any]] = {}
    arrays = set()
    for field in fields:
        label = field.get("variant", "")
        variants.setdefault(label, {})[field["name"]] = sample(field)
        if field.get("array_item"):
            arrays.add(label)
    result = []
    for label, record in variants.items():
        text = json.dumps([record] if label in arrays else record, indent=2, ensure_ascii=False)
        result.append((label, sanitize_rendered_html(highlight(text, "json"))))
    return result
