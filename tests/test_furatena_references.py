"""The public machine references must follow the reader and parser contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from furatena.catalog.autodoc import generate_autodoc_nodes
from furatena.catalog.docs_reference import cli_reference_records, render_docs_reference
from furatena.cli.main import build_parser

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "app/reference-data"


@pytest.fixture()
def generator(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import generate_furatena_references

    return generate_furatena_references


def test_published_references_match_source_even_with_environment_defaults(
    generator, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AWS_REGION", "private-region-sentinel")
    monkeypatch.chdir(tmp_path)
    assert generator.generate(ROOT, check=True) == 0
    for name in ("cli-reference.json", "python-reference.json"):
        raw = (OUTPUT / name).read_text()
        assert "private-region-sentinel" not in raw
        assert str(ROOT) not in raw and str(tmp_path) not in raw
        assert json.loads(raw)["schema_version"] == 1


def test_cli_reference_links_to_the_generated_command_tables() -> None:
    cli = json.loads((OUTPUT / "cli-reference.json").read_text())
    records = {row["command"]: row for row in cli["commands"]}
    assert list(records) == [row["command"] for row in cli_reference_records(build_parser())]
    assert cli["guide_url"] == "/docs/reference/cli/"
    reader = (ROOT / "content/furatena/docs/reference/generated-cli-config.md").read_text()
    assert (
        reader.partition("## Configuration fields")[0]
        == render_docs_reference(build_parser()).partition("## Configuration fields")[0]
    )
    for command, row in records.items():
        assert f"### `{command}`" in reader
        assert row["description"]
        assert row["url"] == cli["url"] + "#" + command.replace(" ", "-")
    serve = {option["label"]: option for option in records["fura serve"]["options"]}
    assert serve["--port"]["type"] == "int"
    assert serve["--preview"]["type"] == "bool"
    assert serve["--preview"]["help"]
    assert records["fura author new"]["description"] == "Create a draft page"


def test_python_reference_is_static_portable_and_links_to_public_symbols(
    generator, tmp_path: Path
) -> None:
    source = tmp_path / "src/furatena"
    source.mkdir(parents=True)
    (source / "api.py").write_text(
        '''"""Public example."""
raise RuntimeError("Do not import me.")

class WidgetConfig:
    """Configuration fields."""
    label: str
    _hidden: str
    __slots__ = ()
    def __hidden(self):
        """SECRET"""

class Widget:
    def config(self) -> WidgetConfig: ...

async def save(key: str, /, *, items: list[int]) -> bool:
    """Save the items."""

def _secret(): """SECRET"""
def __special__(): """SECRET"""
'''
    )
    (source / "_private.py").write_text('"""SECRET"""')
    (source / "ignored.py").write_text('"""SECRET"""')
    config = tmp_path / "config/autodoc.yaml"
    config.parent.mkdir()
    config.write_text(
        "autodoc:\n  python:\n    source_dirs: [src/furatena]\n"
        "    exclude: [ignored.py]\n    output_prefix: example\n"
    )
    reference = generator.python_reference(tmp_path)
    assert "SECRET" not in json.dumps(reference)
    (module,) = reference["modules"]
    assert module["source_path"] == "src/furatena/api.py"
    assert module["url"] == "/example/furatena/api/"
    symbols = {s["qualified_name"]: s for s in module["symbols"]}
    assert symbols["furatena.api.WidgetConfig"]["annotations"] == {"label": "str"}
    save = symbols["furatena.api.save"]
    assert save["signature"] == "async def save(key: str, /, *, items: list[int]) -> bool"
    assert save["annotations"] == {"key": "str", "items": "list[int]", "return": "bool"}
    assert save["description"] == "Save the items."
    assert len({s["url"] for s in symbols.values()}) == len(symbols)
    page = next(
        n for n in generate_autodoc_nodes(config, repo_root=tmp_path) if n.url == module["url"]
    )
    for symbol in symbols.values():
        assert f'id="{symbol["url"].split("#")[1]}"' in page.body_html
    assert "SECRET" not in page.body_html
    assert generator.generate(tmp_path, check=True) == 1
    output = tmp_path / "app/reference-data"
    assert not output.exists()
    assert generator.generate(tmp_path, check=False) == 0
    path = output / "python-reference.json"
    path.write_text("stale")
    assert generator.generate(tmp_path, check=True) == 1
    assert path.read_text() == "stale"
    config.write_text(config.read_text() + "    include_private: true\n")
    with pytest.raises(ValueError, match="public Python"):
        generator.python_reference(tmp_path)
