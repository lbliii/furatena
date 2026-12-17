"""Guard: migrated modules receive settings instead of reading the environment."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SETTINGS_MODULE = ROOT / "src/furatena/settings.py"
# Modules moved onto furatena.settings. Add each module here as it migrates.
MIGRATED = [
    SETTINGS_MODULE.parent / "__init__.py",
    ROOT / "scripts/reader_rollout.py",
    ROOT / "scripts/reader_live.py",
]
ENVIRONMENT_READERS = {"environ", "getenv", "environb"}


def environment_reads(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    os_names = {"os"}
    direct = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            os_names.update(a.asname or a.name for a in node.names if a.name == "os")
        elif isinstance(node, ast.ImportFrom) and node.module == "os":
            direct.update(a.asname or a.name for a in node.names if a.name in ENVIRONMENT_READERS)
    found = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in os_names
            and node.attr in ENVIRONMENT_READERS
        ) or (isinstance(node, ast.Name) and node.id in direct and isinstance(node.ctx, ast.Load)):
            found.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    return found


@pytest.mark.parametrize("path", MIGRATED, ids=lambda p: p.name)
def test_migrated_modules_do_not_read_the_environment(path: Path) -> None:
    assert environment_reads(path) == [], (
        "Read settings from furatena.settings and pass them in, "
        "instead of reading os.environ or os.getenv here."
    )


def test_settings_module_is_the_one_place_that_loads_the_environment() -> None:
    assert environment_reads(SETTINGS_MODULE)
