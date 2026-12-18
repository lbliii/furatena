"""`fura serve --no-autodoc` must not leave `FURA_AUTODOC=0` in the process environment."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from furatena.catalog.docs_app import DocsApp
from furatena.cli.main import main


def _site(tmp_path: Path) -> Path:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Autodoc Env"])
    return app_root


def _serve_without_listening(
    app_root: Path, monkeypatch: pytest.MonkeyPatch, *flags: str
) -> DocsApp:
    started: list[DocsApp] = []
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    monkeypatch.setattr(DocsApp, "run_serve", lambda self, **_: started.append(self))
    main(["--app-root", str(app_root), "serve", *flags])
    (docs,) = started
    return docs


def test_serve_no_autodoc_disables_autodoc_without_changing_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_root = _site(tmp_path)
    monkeypatch.delenv("FURA_AUTODOC", raising=False)

    docs = _serve_without_listening(app_root, monkeypatch, "--no-autodoc", "--preview")

    assert docs.catalog.autodoc_enabled is False
    assert "FURA_AUTODOC" not in os.environ


def test_serve_no_autodoc_does_not_disable_autodoc_for_later_apps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_root = _site(tmp_path)
    monkeypatch.delenv("FURA_AUTODOC", raising=False)

    _serve_without_listening(app_root, monkeypatch, "--no-autodoc", "--preview")
    later = DocsApp.from_paths(app_root / "docs.yaml", repo_root=app_root)

    assert later.catalog.autodoc_enabled is True


def test_serve_no_autodoc_rejected_before_startup_leaves_environment_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_root = _site(tmp_path)
    monkeypatch.delenv("FURA_AUTODOC", raising=False)
    monkeypatch.setenv("FURA_MODE", "preview")

    with pytest.raises(SystemExit, match="loopback host"):
        main(["--app-root", str(app_root), "serve", "--no-autodoc", "--host", "0.0.0.0"])

    assert "FURA_AUTODOC" not in os.environ
