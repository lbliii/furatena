"""Keep private writing notes distinct from reader-facing starter Markdown."""

from __future__ import annotations

import unicodedata
from typing import TYPE_CHECKING

from patitas import parse
from patitas.nodes import Heading, Text

if TYPE_CHECKING:
    from furatena.catalog.models import ContentIR

_MAX_BYTES = 100_000


def reference_text(upload: bytes) -> str:
    """Decode plain text without invoking the catalog's rendering or inclusion pipeline."""
    if len(upload) > _MAX_BYTES:
        raise ValueError(
            "Documentation standards accept up to 100 KB. Split the guide into smaller references."
        )
    try:
        text = upload.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(
            "Save the guide as UTF-8 Markdown or plain text before uploading."
        ) from error
    if any(char not in "\t\r\n" and unicodedata.category(char) == "Cc" for char in text):
        raise ValueError("Remove binary or control characters from the guide and upload it again.")
    if not text.strip():
        raise ValueError("Add text to the style guide before uploading.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def section_titles(reference: str) -> tuple[str, ...]:
    """Select top-level ATX section labels, ignoring quoted, commented and fenced examples."""
    if reference.lstrip().partition("\n")[0].rstrip() in ("---", "+++"):
        raise ValueError("Remove front matter from the template before creating a draft.")
    sections: list[str] = []
    for node in parse(reference).children:
        if not isinstance(node, Heading) or node.level != 2 or node.style != "atx":
            continue
        # Do not re-emit links, HTML, directives or explicit IDs from a private reference.
        label = "".join(part.content for part in node.children if isinstance(part, Text)).strip()
        if (
            not label
            or node.explicit_id
            or any(not isinstance(part, Text) for part in node.children)
            or any(c in label for c in "<>[]{}\\\r\n\u2028\u2029")
        ):
            raise ValueError(
                "Use plain text for each ## template heading. Keep markup in the notes below it."
            )
        sections.append(label)
    if not sections:
        raise ValueError(
            "Add a ## section heading to the article template before creating a draft."
        )
    return tuple(sections)


def starter_markdown(reference: str) -> str:
    """Use only reviewed section labels. Never copy a reference body into an article."""
    sections = (f"## {title}\n\n[Write here]" for title in section_titles(reference))
    return "# [Article title]\n\n" + "\n\n".join(sections) + "\n"


def missing_sections(content: ContentIR, required: tuple[str, ...]) -> tuple[str, ...]:
    """Check only explicit requirements, using semantic headings across input formats."""

    def key(title: str) -> str:
        return unicodedata.normalize("NFC", " ".join(title.split())).casefold()

    headings = {key(h.text) for h in content.headings if h.level == 2}
    return tuple(title for title in required if key(title) not in headings)
