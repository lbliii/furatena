"""Importable ASGI application for the default Furatena documentation site.

Configure the app in ``docs.yaml``. Start it through the canonical CLI::

    uv run fura serve
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))


def _require_deps() -> None:
    missing: list[str] = []
    try:
        import patitas  # noqa: F401
    except ImportError:
        missing.append("patitas (chirp[markdown])")
    try:
        import yaml  # noqa: F401
    except ImportError:
        missing.append("pyyaml")
    if missing:
        print("Missing packages for the docs app:", ", ".join(missing))
        print("From the repo root, run once: make install")
        raise SystemExit(1)


_require_deps()

from chirp.app import App

from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeMode, resolve_serve_config

DOCS_CONFIG = ROOT / "docs.yaml"
FROZEN_DIR = ROOT / "frozen"
AUTODOC_CONFIG = REPO / "config" / "autodoc.yaml"


def _env_serve_mode() -> ServeMode:
    if os.environ.get("FURA_FROZEN"):
        return ServeMode.PREVIEW
    raw = os.environ.get("FURA_MODE", "").strip().lower()
    return ServeMode(raw) if raw else ServeMode.AUTHOR


def build_docs_app() -> DocsApp:
    serve = resolve_serve_config(_env_serve_mode(), frozen_dir=FROZEN_DIR)
    return DocsApp.from_paths(
        DOCS_CONFIG,
        repo_root=REPO,
        autodoc_config=AUTODOC_CONFIG,
        serve=serve,
    )


_docs = build_docs_app()
app = _docs.app
catalog = _docs.catalog
embedding_index = _docs.embedding_index


def create_app() -> App:
    """Factory for tests and ``fura serve``."""
    return app
