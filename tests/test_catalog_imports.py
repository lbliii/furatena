"""Fresh-interpreter checks for the public catalog imports."""

import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    "entry_point",
    [
        "from furatena.catalog import DocsApp",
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


def test_legacy_authoring_imports_resolve_to_catalog_operations() -> None:
    from furatena.catalog import authoring
    from furatena.cli import authoring as legacy

    for name in (
        "AuthorDiagnostic",
        "AuthorOperationResult",
        "ResolvedAuthorTarget",
        "author_apply_edit",
        "author_new",
        "author_read_source",
        "author_save_source",
        "author_status",
        "author_transition",
        "author_validate",
    ):
        assert getattr(legacy, name) is getattr(authoring, name)


def test_model_import_leaves_web_app_and_cli_unloaded() -> None:
    code = """
import sys
from furatena.catalog.models import DocNode, TocEntry

from furatena import catalog
assert (catalog.DocNode, catalog.TocEntry) == (DocNode, TocEntry)
assert set(catalog.__all__).issubset(dir(catalog))
heavy = {"furatena.catalog.docs_app", "furatena.cli", "furatena.cli.main", "chirp", "kida"}
assert not (heavy & sys.modules.keys()), sorted(heavy & sys.modules.keys())
"""
    subprocess.run(
        [sys.executable, "-I", "-X", "gil=0", "-c", code],
        timeout=15,
        check=True,
    )


def test_catalog_exports_resolve_to_their_defining_objects() -> None:
    from furatena import catalog
    from furatena.catalog import docs_app, loader, models, registry, view_kinds, views

    expected = {
        "VIEW_KINDS": view_kinds.VIEW_KINDS,
        "CatalogRegistry": registry.CatalogRegistry,
        "DocCatalog": loader.DocCatalog,
        "DocNode": models.DocNode,
        "DocsApp": docs_app.DocsApp,
        "MountConfig": registry.MountConfig,
        "TocEntry": models.TocEntry,
        "ViewKindSpec": view_kinds.ViewKindSpec,
        "ViewRegistry": views.ViewRegistry,
        "load_mounts": registry.load_mounts,
    }
    assert set(catalog.__all__) == set(expected)
    for name, value in expected.items():
        assert getattr(catalog, name) is value
    missing = "missing_export"
    with pytest.raises(AttributeError, match=missing):
        getattr(catalog, missing)
