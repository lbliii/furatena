"""Offline mutations of the historical reader comparison."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def upgrade(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import reader_upgrade

    return reader_upgrade


def test_firefox_covers_every_library_once_per_snapshot(monkeypatch, upgrade) -> None:
    monkeypatch.delenv("FURA_INCLUDE_ARCHIVED_READERS", raising=False)
    from scripts.migrated_readers import PINS, SNAPSHOTS

    workflow = yaml.safe_load((ROOT / ".github/workflows/reader-upgrades.yml").read_text())
    assert "pull_request" in (workflow.get("on") or workflow[True])
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["firefox"]
    assert "if" not in job and "continue-on-error" not in job
    assert job["env"]["FURA_READER_BROWSERS"] == "firefox"
    assert "matrix.shard" in job["env"]["FURA_READER_SHARD"]
    assert any(step.get("run") == "make ci-migrated-readers" for step in job["steps"])
    assert "matrix.snapshot" in job["env"]["FURA_READER_SNAPSHOT"]
    assert (
        sorted(job["strategy"]["matrix"]["snapshot"])
        == sorted(SNAPSHOTS)
        == ["current", "previous"]
    )
    assert all(pins.keys() == PINS.keys() for pins in SNAPSHOTS.values())
    assert all(SNAPSHOTS["current"][name] != SNAPSHOTS["previous"][name] for name in PINS)
    matrix = job["strategy"]["matrix"]["shard"]
    actual = [name for index in matrix for name in upgrade.shard(tuple(PINS), index)]
    assert (
        sorted(actual)
        == sorted(PINS)
        == ["chirp", "kida", "milo-cli", "patitas", "pounce", "rosettes", "zoomies"]
    )
    with pytest.raises(ValueError):
        upgrade.shard(tuple(PINS), "0/3")


def test_changed_lock_requires_review(tmp_path, upgrade) -> None:
    wheel = tmp_path / "furatena-0.6.1-py3-none-any.whl"
    wheel.write_bytes(b"not installed")
    with pytest.raises(ValueError, match=r"publisher\.txt"):
        upgrade.install(tmp_path / "envs", b"furatena==9.0.0\n", wheel)


@pytest.fixture
def pair(tmp_path: Path) -> tuple[Path, Path]:
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    page = {"node_id": "guide", "url": "/example/docs/", "title": "Guide"}
    for name, data in (
        ("catalog", {"pages": [page], "edges": [{"to": "target"}]}),
        ("routes", {"routes": ["/example/docs/"]}),
        ("search", {"entries": [page]}),
        ("semantic", {"chunks": [page]}),
    ):
        (old / f"{name}.json").write_text(json.dumps(data))
    (old / "index.html").write_text(
        '<link rel="canonical" href="/example/docs/"><h1 id="intro">Guide</h1>'
        '<a href="/example/docs/#intro">Read</a>'
    )
    (old / "index.md").write_text("# Guide")
    (old / "index.txt").write_text("Guide")
    shutil.copytree(old, new)
    return old, new


@pytest.mark.parametrize(
    ("filename", "removed", "reason"),
    [
        ("index.html", ' id="intro"', "fragment"),
        ("index.html", ' href="/example/docs/"', "canonical"),
        ("index.html", ' href="/example/docs/#intro"', "link"),
        ("index.md", "Guide", "downloadable"),
        ("index.txt", "Guide", "downloadable"),
        ("routes.json", "/example/docs/", "routes"),
        ("catalog.json", "example", "membership"),
        ("catalog.json", "target", "graph edges"),
        ("search.json", "Guide", "membership"),
        ("semantic.json", "Guide", "membership"),
    ],
)
def test_upgrade_blocks_loss(pair, upgrade, filename, removed, reason) -> None:
    old, new = pair
    upgrade.compare_exports(old, new, version="0.6.1")
    path = new / filename
    path.write_text(path.read_text().replace(removed, ""))
    with pytest.raises(AssertionError, match=reason):
        upgrade.compare_exports(old, new, version="0.6.1")


def test_allow_only_reviewed_api_changes(pair, upgrade) -> None:
    old, new = pair
    for root in pair:
        (root / "api").mkdir()
    (old / "api/demo.md").write_text(
        "# demo\n\n# `demo`\n\n## `demo.__dir__`\n\nHidden\n\n## `demo.run`\n\ndef run(count: int)"
    )
    path = new / "api/demo.md"
    path.write_text("# demo\n\n## `demo.run`\n\ndef run(key, /, *, count: int)")
    upgrade.compare_exports(old, new, version="0.6.1")
    path.write_text(path.read_text().replace("count: int", "other: str"))
    with pytest.raises(AssertionError, match=r"api/demo\.md"):
        upgrade.compare_exports(old, new, version="0.6.1")


def test_motion_release_preserves_modern_api_signatures(pair, upgrade) -> None:
    old, new = pair
    for root in pair:
        (root / "api").mkdir()
    header = "# demo\n\n"
    signature = "## `demo.run`\n\ndef run(key, /, *, count: int)"
    (old / "api/demo.md").write_text(header + "# `demo`\n\n" + signature)
    path = new / "api/demo.md"
    path.write_text(header + signature)
    upgrade.compare_exports(old, new, version="0.6.2")
    for change in ("key, /, ", "*, "):
        path.write_text(header + signature.replace(change, ""))
        with pytest.raises(AssertionError, match=r"api/demo\.md"):
            upgrade.compare_exports(old, new, version="0.6.2")


def test_symbol_browser_keeps_heading_targets_and_original_api_content(pair, upgrade) -> None:
    old, new = pair
    for root in pair:
        (root / "api").mkdir()
    heading = '<h2 id="run">run</h2>'
    (old / "api/index.html").write_text(
        heading + '<aside id="toc-panel"><a href="#run">run</a></aside>'
    )
    html = new / "api/index.html"
    html.write_text('<div data-reference-layout="python" data-python="{}">' + heading + "</div>")
    signature = "# demo\n\ndef run(count: int)\n\n"
    (old / "api/index.md").write_text(signature)
    md = new / "api/index.md"
    md.write_text(
        signature
        + "| Parameter | Type | Default |\n| --- | --- | --- |\n| `count` | int | required |\n\n**Returns** str"
    )
    upgrade.compare_exports(old, new, version="0.6.2")
    html.write_text(html.read_text().replace('id="run"', 'id="broken"'))
    with pytest.raises(AssertionError, match="fragment"):
        upgrade.compare_exports(old, new, version="0.6.2")
    html.write_text(html.read_text().replace('id="broken"', 'id="run"'))
    md.write_text(md.read_text().replace("count: int", "value: int"))
    with pytest.raises(AssertionError, match="downloadable"):
        upgrade.compare_exports(old, new, version="0.6.2")


def test_reference_release_preserves_generated_parameters(pair, upgrade) -> None:
    old, new = pair
    for root in pair:
        (root / "api").mkdir()
    table = "| Parameter | Type | Default |\n| --- | --- | --- |\n| `count` | int | required |"
    (old / "api/demo.md").write_text("# demo\n\n# `demo`\n\n" + table)
    path = new / "api/demo.md"
    path.write_text("# demo\n\n" + table)
    upgrade.compare_exports(old, new, version="0.6.3")
    path.write_text("# demo")
    with pytest.raises(AssertionError, match="downloadable"):
        upgrade.compare_exports(old, new, version="0.6.3")
