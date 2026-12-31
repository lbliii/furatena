"""Offline release-gate checks. Exercise failure paths without fetching upstream repos."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def scale(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import benchmark_scale

    return benchmark_scale


def test_every_scale_metric_blocks_invalid_or_regressed_results(scale) -> None:
    measured = dict.fromkeys(scale.BUDGETS, 100.0)
    acceptable = {k: 100 * factor for k, factor in scale.BUDGETS.items()}
    assert not scale.check_budget(measured, acceptable)
    assert scale.check_budget(measured, measured)
    for metric in measured:
        candidate = acceptable.copy()
        candidate.pop(metric)
        assert scale.check_budget(measured, candidate)
        assert scale.check_budget(candidate, measured)
        for bad in (
            False,
            0,
            -1,
            float("nan"),
            float("inf"),
            50 if metric.endswith("_rps") else 200,
        ):
            candidate[metric] = bad
            (issue,) = scale.check_budget(measured, candidate)
            assert metric in issue


def test_qualification_requires_both_sites_and_the_same_staged_wheel(scale) -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/python-qualify.yml").read_text())
    jobs = workflow["jobs"]
    assert jobs["scale"]["needs"] == "qualify"
    assert (
        set(jobs["scale"]["strategy"]["matrix"]["site"])
        == set(scale.SITES)
        == {"datadog", "kubernetes"}
    )
    assert set(jobs["seal"]["needs"]) == {"qualify", "scale"}
    assert all(
        "if" not in jobs[k] and "continue-on-error" not in jobs[k] for k in ("scale", "seal")
    )
    assert any(
        step.get("run", "").startswith("make ci-scale ") and not step.get("continue-on-error")
        for step in jobs["scale"]["steps"]
    )
    for name in ("scale", "seal"):
        (download,) = [
            step for step in jobs[name]["steps"] if "download-artifact" in step.get("uses", "")
        ]
        assert download["with"]["artifact-ids"] == "${{ needs.qualify.outputs.candidate }}"
    assert not any(
        "qualified_python_dist.py record" in s.get("run", "") for s in jobs["qualify"]["steps"]
    )
    assert any("qualified_python_dist.py record" in s.get("run", "") for s in jobs["seal"]["steps"])
    assert (
        "benchmark_scale.py"
        in (ROOT / "Makefile").read_text().split("\nci-scale:\n")[1].split("\n\n")[0]
    )


def test_qualification_rejects_short_or_duplicate_workloads(scale, tmp_path) -> None:
    from dataclasses import replace

    fixture = replace(scale.SITES["datadog"], pages=2, locales=2, entries=2)
    frozen = tmp_path / "frozen"
    frozen.mkdir()
    rows = [
        {"node_id": "one", "url": "/", "source_path": "index.md"},
        {"node_id": "two", "url": "/fr/", "source_path": "_locale/fr/index.md"},
    ]

    def write(pages, entries):
        (frozen / "meta.json").write_text(json.dumps({"pages": pages}))
        (frozen / "search.json").write_text(json.dumps({"entries": entries}))

    write(rows, rows)
    scale.catalog_check(tmp_path, fixture)
    for pages, entries in (
        (rows[:1], rows),
        (rows, rows[:1]),
        (rows, rows[:1] * 2),
        (rows[:1] * 2, rows),
        (rows, [rows[0], dict(rows[1], node_id="outside")]),
    ):
        write(pages, entries)
        with pytest.raises(ValueError):
            scale.catalog_check(tmp_path, fixture)


def test_failed_measurement_retains_a_negative_report(scale, monkeypatch, tmp_path) -> None:
    report = tmp_path / "results.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "benchmark_scale",
            "--site",
            "datadog",
            "--prepared",
            "fixture",
            "--dist",
            str(tmp_path),
            "--baseline",
            "src",
            "--report",
            str(report),
        ],
    )
    with pytest.raises(ValueError, match="wheel"):
        scale.main()
    assert json.loads(report.read_bytes())["passed"] is False


def test_query_probe_rejects_an_unrelated_page(scale, monkeypatch) -> None:
    monkeypatch.setattr(scale, "fetch", lambda *_: b"<html>no results</html>")
    with pytest.raises(ValueError, match="target first"):
        scale.traffic("http://127.0.0.1", scale.SITES["kubernetes"])


def test_fetch_pinned_uses_detached_local_revision_and_discards_git_data(
    scale, tmp_path, monkeypatch
) -> None:
    import subprocess

    origin = tmp_path / "fixture"
    (origin / "hugo").mkdir(parents=True)
    (origin / "unneeded").mkdir()
    guide = origin / "hugo/guide.md"
    guide.write_text("pinned")
    (origin / "unneeded/extra.md").write_text("unused")

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.com", *args],
            cwd=origin,
            text=True,
        ).strip()

    git("init", "--quiet")
    git("add", ".")
    git("-c", "commit.gpgsign=false", "commit", "-qm", "pin")
    revision = git("rev-parse", "HEAD")
    guide.write_text("advanced")
    git("-c", "commit.gpgsign=false", "commit", "-qam", "advance")
    monkeypatch.setitem(scale.UPSTREAM, "datadog", ("local/fixture", revision))
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{origin.as_uri()}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "https://github.com/local/fixture.git")
    checkout = tmp_path / "checkout"
    scale.fetch_pinned("datadog", checkout)
    assert (checkout / "hugo/guide.md").read_text() == "pinned"
    assert not (checkout / ".git").exists()
    assert not (checkout / "unneeded").exists()


@pytest.mark.parametrize("failure", ["missing_update", "stale_undo", "interrupted"])
def test_static_gate_rejects_stale_artifacts_and_restores_source(
    scale, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    site = scale.SITES["kubernetes"]
    source = tmp_path / "content" / (site.edit + ".md")
    source.parent.mkdir(parents=True)
    original = site.needle.encode()
    source.write_bytes(original)
    public = tmp_path / "public"
    page = public / site.edit / "index.html"
    page.parent.mkdir(parents=True)
    search = public / "search.json"

    def build(root: Path, app: Path, phase: str) -> dict[str, float]:
        body = source.read_bytes()
        if phase == "edit" and failure == "interrupted":
            raise RuntimeError("Interrupted during export")
        for target in (
            page,
            page.with_suffix(".md"),
            page.with_suffix(".txt"),
            search,
            public / "catalog.json",
            public / "llms-full.txt",
        ):
            if target == search and (
                (phase == "edit" and failure == "missing_update")
                or (phase == "undo" and failure == "stale_undo")
            ):
                continue
            target.write_bytes(body)
        return {phase + "_seconds": 1.0}

    monkeypatch.setattr(scale, "measure", build)
    if failure == "interrupted":
        with pytest.raises(RuntimeError, match="Interrupted"):
            scale.static(tmp_path, tmp_path, site)
    else:
        reason = "Missing update" if failure == "missing_update" else "Stale edit"
        with pytest.raises(ValueError, match=reason):
            scale.static(tmp_path, tmp_path, site)
    assert source.read_bytes() == original
