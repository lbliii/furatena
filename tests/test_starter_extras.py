"""Lean minimal starter and opt-in extras (OG images, /develop/, PDF)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from furatena.cli.main import main, run_command


def test_minimal_starter_omits_extras_by_default(tmp_path: Path, capsys) -> None:
    site = tmp_path / "lean"
    init_res = run_command(["init", str(site), "--name", "Lean Docs", "--json"])
    assert init_res is not None and init_res.ok

    build_res = run_command(["--app-root", str(site), "build", "--json"])
    assert build_res is not None and build_res.ok

    public = site / "public"
    assert not (public / "og").exists()
    assert not (public / "develop").exists()
    index_html = (public / "index.html").read_text(encoding="utf-8")
    assert 'property="og:image"' not in index_html
    assert 'href="/develop/"' not in index_html

    capsys.readouterr()
    with pytest.raises(SystemExit) as exc_info:
        main(["--app-root", str(site), "pdf", "--json"])
    assert exc_info.value.code != 0
    payload = json.loads(capsys.readouterr().out)
    assert not payload["ok"]
    assert any("extras.pdf" in d["message"] for d in payload["diagnostics"])


def test_starter_extras_opt_in_enables_og_develop_and_pdf(tmp_path: Path, capsys) -> None:
    site = tmp_path / "full"
    init_res = run_command(
        [
            "init",
            str(site),
            "--name",
            "Full Docs",
            "--with-og-images",
            "--with-develop",
            "--with-pdf",
            "--json",
        ]
    )
    assert init_res is not None and init_res.ok

    build_res = run_command(["--app-root", str(site), "build", "--json"])
    assert build_res is not None and build_res.ok

    public = site / "public"
    assert (public / "og").is_dir() and any((public / "og").iterdir())
    assert (public / "develop" / "index.html").is_file()

    capsys.readouterr()
    main(["--app-root", str(site), "pdf", "--page", "/docs/get-started/", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"]
    assert payload["data"]["page_count"] == 1
