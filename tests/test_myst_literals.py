"""MyST role lowering must preserve the text readers copy from examples."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path

import pytest

from furatena.catalog.loader import DocCatalog
from furatena.catalog.sources import MountSourceConfig
from furatena.catalog.sources.adapters.myst import myst_to_markdown

_REF = "{ref}`Intro <intro>`"
_DOC = "{doc}`Install <docs/install>`"
_MARKDOWN = f"See {_REF}."
_PYTHON = f'example = "{_DOC}"'
_GUIDE = f"{_MARKDOWN}\n\n```markdown\n{_MARKDOWN}\n```\n\n```python\n{_PYTHON}\n```\n"


@pytest.mark.parametrize(
    "literal",
    [
        pytest.param(f"`` {_REF} and {_DOC} ``", id="inline"),
        pytest.param(f"    {_MARKDOWN}\n    {_PYTHON}", id="indented"),
        pytest.param(f"```markdown\n{_REF} and {_DOC}\n```", id="fence"),
        pytest.param(f"~~~markdown\n```python\n{_PYTHON}\n```\n{_REF}\n~~~", id="nested"),
        pytest.param(
            f"````markdown\n```python\n{_PYTHON}\n```\n{_REF}\n````", id="longer-outer-fence"
        ),
        pytest.param(rf"\{_REF} and \{_DOC}", id="escaped"),
    ],
)
def test_lower_only_prose_around_literal_examples(literal: str) -> None:
    source = f"See {_REF}.\n\n{literal}\n\nRead {_DOC}.\n"
    expected = f"See [Intro](#intro).\n\n{literal}\n\nRead [Install](/docs/install/).\n"
    assert myst_to_markdown(source) == expected


class _CodeText(HTMLParser):
    """Read code text across syntax highlighting spans without the copy button."""

    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[str] = []
        self.in_code = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "code":
            self.blocks.append("")
            self.in_code = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "code":
            self.in_code = False

    def handle_data(self, data: str) -> None:
        if self.in_code:
            self.blocks[-1] += data


@pytest.mark.parametrize("extension", ["md", "myst"])
def test_catalog_preserves_copyable_and_searchable_role_examples(
    tmp_path: Path, extension: str
) -> None:
    (tmp_path / f"guide.{extension}").write_text(_GUIDE, encoding="utf-8")
    config = MountSourceConfig.from_mount_dict({"extensions": [".md", ".myst"]})
    catalog = DocCatalog(tmp_path, autodoc=False, source_config=config)
    page = catalog.get_by_slug("guide")
    assert page is not None
    assert page.body_md == _GUIDE
    assert page.content_ir is not None
    if extension == "myst":
        assert [(link.href, link.line) for link in page.content_ir.links] == [("#intro", 1)]

    code = _CodeText()
    code.feed(page.body_html)
    code.close()
    assert [block.rstrip("\n") for block in code.blocks] == [_MARKDOWN, _PYTHON]
    for example in (_MARKDOWN, _PYTHON):
        assert example in page.body_text
        assert any(example in section.text for section in page.sections)
