"""Public document selection, visibility and publication for fura pmd."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from furatena.catalog import pmd_export
from furatena.cli.main import main


@pytest.fixture
def app(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    root = tmp_path / "site"
    main(["init", str(root)])
    capsys.readouterr()
    docs = root / "content" / "docs"
    for name, policy in {
        "draft": "draft: true",
        "private": "visibility: private",
        "protected": "visibility: internal\naccess:\n  teams: [security]",
        "archived": "visibility: archived\narchived_at: 2026-07-01",
    }.items():
        (docs / f"{name}.md").write_text(
            f"---\ntitle: Hidden {name}\n{policy}\n---\n# Nonpublic\n\nCANARY_{name}\n"
        )
    (docs / "intro.md").write_text(
        "---\ntitle: Intro\n---\n# Intro\n\n:::{note} Hello\nRead this.\n:::\n"
    )
    return root


def _command(app: Path, output: Path, *args: str) -> list[str]:
    return ["--app-root", str(app), "pmd", str(output), "--json", "--no-autodoc", *args]


def test_missing_translator_and_forbidden_pages(
    app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pmd_export, "import_module", lambda name: SimpleNamespace())
    output = app / "results"
    for name in ("private", "protected", "draft", "archived", "unknown", "intro"):
        with pytest.raises(SystemExit, match="3"):
            main(_command(app, output, "--page", f"/docs/{name}/"))
        error = json.loads(capsys.readouterr().out)
        assert not error["ok"]
        expected = "Patitas build" if name == "intro" else "unknown or non-public"
        assert expected in error["summary"]
        assert not output.exists()


def test_selection_and_atomic_strict_failure(
    app: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = []

    def translate(source: str, **kwargs: str) -> tuple[str, tuple[str, ...]]:
        assert "CANARY_" not in source
        seen.append(kwargs["path"])
        return source, ("review conversion",) if kwargs["title"] == "Intro" else ()

    monkeypatch.setattr(pmd_export, "_translator", lambda: translate)
    output = app / "results"
    with pytest.raises(SystemExit, match="1"):
        main(_command(app, output, "--strict"))
    assert not output.exists() and not list(app.glob(".pmd-*"))
    assert "review conversion" in capsys.readouterr().out
    assert "/docs/intro/" in seen and "/" in seen
    (app / "content" / "docs" / "other.html").write_text("<h1>Other</h1>")
    main(_command(app, app / "mixed"))
    mixed = json.loads(capsys.readouterr().out)
    assert any("other" in d["message"] and "omitted" in d["message"] for d in mixed["diagnostics"])
    seen.clear()
    main(_command(app, output, "--collection", "docs/guides"))
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] and result["data"]["paths"]
    assert all(url.startswith("/docs/guides/") for url in seen)
    assert all(Path(path).is_file() for path in result["data"]["paths"])
    with pytest.raises(SystemExit, match="3"):
        main(_command(app, output))
    assert "already exists" in capsys.readouterr().out


def test_pmd_live_and_frozen_match(app: Path, capsys: pytest.CaptureFixture[str]) -> None:
    translator = pytest.importorskip("patitas.export")
    if not hasattr(translator, "export_pmd"):
        pytest.skip("requires the experimental Patitas PMD exporter")
    main(["--app-root", str(app), "build", "--catalog-only"])
    capsys.readouterr()
    contents = []
    for label, options in (("live", []), ("snapshot", ["--frozen", str(app / "frozen")])):
        main(_command(app, app / label, *options))
        result = json.loads(capsys.readouterr().out)
        files = {Path(p).name: Path(p).read_bytes() for p in result["data"]["paths"]}
        assert files and all(b"CANARY_" not in data for data in files.values())
        intro = next(data for name, data in files.items() if name.startswith("docs-intro-"))
        assert intro.startswith(b"%PMD-0.1\n%PMD:meta\ntitle: Intro\n%PMD:body\n")
        assert b"> **Note" in intro and b"Read this." in intro
        contents.append(files)
    assert contents[0] == contents[1]
