"""Project examples publish only an explicit, portable wheel set."""

from pathlib import Path
from zipfile import ZipFile

import pytest

from furatena.catalog.example_runtime import BUNDLE, prepare, validate_bundle


def test_bundle_is_a_closed_set_of_public_assets(tmp_path: Path) -> None:
    for name in BUNDLE:
        (tmp_path / name).write_bytes(b"runtime")
    (tmp_path / "pyodide-lock.json").write_text('{"info":{"python":"3.14.2"}}')
    wheel = tmp_path / "sample-1-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr("sample-1.dist-info/METADATA", "Name: sample\nVersion: 1\n")
        archive.writestr("sample/__init__.py", "raise RuntimeError")
    output = tmp_path / "example-python"
    setup = tmp_path / "setup.py"
    setup.write_text("raise RuntimeError")
    prepare(tmp_path, [wheel], output, setup=setup)
    validate_bundle(output)
    with ZipFile(output / "project.zip") as project:
        assert project.read("_furatena_setup.py") == setup.read_bytes()
        assert project.read("sample/__init__.py") == b"raise RuntimeError"
    with pytest.raises(ValueError):
        prepare(tmp_path, [wheel], output)
    with pytest.raises(ValueError):
        prepare(tmp_path, [wheel, wheel], tmp_path / "overlap")
    (output / "project.zip").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Rebuild"):
        validate_bundle(output)
    (output / ".env").touch()
    with pytest.raises(ValueError, match="Publish only"):
        validate_bundle(output)
    with ZipFile(wheel, "a") as archive:
        archive.writestr("../bad.py", "")
    with pytest.raises(ValueError, match="Unsupported"):
        prepare(tmp_path, [wheel], tmp_path / "unsafe")


@pytest.mark.parametrize(
    ("code", "runtime"),
    [
        ("from math import sqrt\nprint(sqrt(9))", "browser"),
        ('print("return <value>")', "browser"),
        ("def answer():\n    return 42\nprint(answer())", "browser"),
        ("return 42", "fragment"),
        ("if True:\n    return 42\nprint(1)", "fragment"),
        ("def answer():\n    print(42)", "fragment"),
        ("print(response.ok)", "fragment"),
        ("from pathlib import Path\nprint(Path('report.json').read_text())", "fragment"),
        ("from kida import Environment\nprint(Environment())", "project"),
        (">>> 1 + 2\n3", "project"),
    ],
)
def test_reader_checks_python_without_executing_it(code: str, runtime: str) -> None:
    from furatena.catalog.docs_contracts import python_example_runtime

    assert python_example_runtime(code) == runtime
