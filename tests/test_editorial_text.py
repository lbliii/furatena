"""Only explicit article section labels become starter text."""

import pytest
from patitas import parse

from furatena.catalog._editorial_text import (
    missing_sections,
    reference_text,
    section_titles,
    starter_markdown,
)
from furatena.catalog.content_ir import extract_content_ir


def test_reference_preserves_notes_without_evaluating_markup() -> None:
    body = "  Code sample  \n\n:::{include} private-notes\n:::\n<script>example()</script>\n"
    assert reference_text(body.replace("\n", "\r\n").encode("utf-8-sig")) == body


@pytest.mark.parametrize("data", [b"", b" \t\n", b"no\0binary", b"\xff", b"\x1b[0m"])
def test_reference_rejects_malformed_uploads(data: bytes) -> None:
    with pytest.raises(ValueError):
        reference_text(data)


def test_limit_counts_uploaded_bytes_before_decoding() -> None:
    limit = "ñ".encode() * 50_000
    assert reference_text(limit) == "ñ" * 50_000
    with pytest.raises(ValueError, match="100 KB"):
        reference_text(limit + b"x")


def test_template_scaffold_keeps_only_top_level_sections() -> None:
    text = """# Private template title

## Setup
Private author instructions.

> ## Private example

```markdown
## Private example
```

<!--
## Private note
-->

:::{note}
## Private example
:::

### Private subsection

## Résultat
Private checklist
"""
    assert starter_markdown(text) == (
        "# [Article title]\n\n## Setup\n\n[Write here]\n\n## Résultat\n\n[Write here]\n"
    )
    content = extract_content_ir(parse(starter_markdown(text)))
    assert missing_sections(content, ("Setup", "Re\u0301sultat")) == ()


@pytest.mark.parametrize(
    "source",
    [
        "# Only a title",
        "## [Private](https://example.invalid)",
        "## <em>Note</em>",
        "## Hidden {#internal}",
        "---\n## private metadata\n---\n## Public",
        "## &#60;script&#62;",
    ],
)
def test_ambiguous_or_unsafe_outline_does_not_produce_a_draft(source: str) -> None:
    with pytest.raises(ValueError):
        section_titles(source)


def test_guidance_is_not_a_requirement() -> None:
    content = extract_content_ir(parse("## Quick   start\n\n### Details\n\n~~~\n## Notes\n~~~"))
    assert missing_sections(content, ()) == ()
    assert missing_sections(content, ("quick start", "Notes", "Details")) == ("Notes", "Details")
