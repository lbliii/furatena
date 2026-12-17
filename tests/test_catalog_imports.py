"""Fresh-interpreter checks for the public catalog imports."""

import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    "entry_point",
    [
        "from furatena.catalog.docs_app import DocsApp",
        "from furatena.catalog.route_registrars import register_author_routes",
        "from furatena.catalog.mcp import FuraMCPServer",
    ],
    ids=["web-app", "studio-routes", "mcp"],
)
def test_authoring_entry_point_leaves_cli_unloaded(entry_point: str) -> None:
    code = f"""
import sys
{entry_point}
loaded = [
    name for name in sys.modules
    if name == "furatena.cli" or name.startswith("furatena.cli.")
]
assert not loaded, sorted(loaded)
"""
    subprocess.run([sys.executable, "-I", "-X", "gil=0", "-c", code], timeout=15, check=True)


def test_model_import_leaves_web_app_and_cli_unloaded() -> None:
    code = """
import sys
from furatena.catalog.models import DocNode, TocEntry
heavy = {"furatena.catalog.docs_app", "furatena.cli", "furatena.cli.main", "chirp", "kida"}
assert not (heavy & sys.modules.keys()), sorted(heavy & sys.modules.keys())
"""
    subprocess.run(
        [sys.executable, "-I", "-X", "gil=0", "-c", code],
        timeout=15,
        check=True,
    )
