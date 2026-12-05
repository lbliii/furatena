"""Documentation catalog — docs as data."""

from importlib import import_module
from typing import TYPE_CHECKING

from furatena.catalog.models import DocNode, TocEntry
from furatena.catalog.view_kinds import VIEW_KINDS, ViewKindSpec

if TYPE_CHECKING:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.loader import DocCatalog
    from furatena.catalog.registry import CatalogRegistry, MountConfig, load_mounts
    from furatena.catalog.views import ViewRegistry

__all__ = [
    "VIEW_KINDS",
    "CatalogRegistry",
    "DocCatalog",
    "DocNode",
    "DocsApp",
    "MountConfig",
    "TocEntry",
    "ViewKindSpec",
    "ViewRegistry",
    "load_mounts",
]

_LAZY_MODULES = {
    "CatalogRegistry": ".registry",
    "DocCatalog": ".loader",
    "DocsApp": ".docs_app",
    "MountConfig": ".registry",
    "ViewRegistry": ".views",
    "load_mounts": ".registry",
}


def __getattr__(name: str) -> object:
    module = _LAZY_MODULES.get(name)
    if module is None:
        raise AttributeError(f"Module {__name__!r} does not export an attribute named {name!r}.")
    return getattr(import_module(module, __name__), name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
