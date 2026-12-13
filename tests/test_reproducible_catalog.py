"""A frozen API slice follows source bytes, independent of checkout and clock."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from furatena.catalog.autodoc_cache import autodoc_fingerprint, load_cached_autodoc_nodes
from furatena.catalog.registry import CatalogRegistry
from furatena.catalog.runtime import ServeMode
from furatena.cli.main import run_command


@pytest.fixture
def site(tmp_path: Path) -> Path:
    root = tmp_path / "first/site"
    source = root.parent / "src/sample"
    source.mkdir(parents=True)
    (source / "cache.py").write_text('"""Cache.\n\nOriginal example."""')
    run_command(["init", str(root), "--name", "Sample"])
    (root / "config").mkdir(exist_ok=True)
    (root / "config/autodoc.yaml").write_text(
        "autodoc:\n  python:\n    source_dirs: [../src/sample]\n    exclude: [hidden.py]\n"
    )
    return root


def _replace(path: Path, old: str, new: str) -> None:
    stat = path.stat()
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new))
    assert path.stat().st_size == stat.st_size
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))


def _export(site: Path, *options: str) -> None:
    run_command(["--app-root", str(site), "export", *options])


def test_frozen_inputs_follow_extraction(site: Path) -> None:
    config = site / "config/autodoc.yaml"
    source = site.parent / "src/sample"

    def fingerprint() -> str:
        return autodoc_fingerprint(config, repo_root=site)

    initial = fingerprint()
    (source / "cache.py").touch()
    (source / "hidden.py").write_text('"""Hidden."""')
    assert fingerprint() == initial
    added = source / "other.py"
    added.write_text('"""New."""')
    expanded = fingerprint()
    assert expanded != initial
    moved = added.rename(source / "new.py")
    assert fingerprint() not in (initial, expanded)
    moved.unlink()
    assert fingerprint() == initial
    config.write_text(
        config.read_text() + "  openapi:\n    enabled: true\n    specs: [{path: api.json}]\n"
    )
    spec = site / "api.json"
    spec.write_text('{"title": "A"}')
    before = fingerprint()
    _replace(spec, '"A"', '"B"')
    assert fingerprint() != before


def test_clean_exports_are_identical_across_roots(site: Path, tmp_path: Path) -> None:
    second = tmp_path / "elsewhere/second/site"
    shutil.copytree(site.parent, second.parent)
    snapshots = []
    for root in (site, second):
        _export(root, "--fresh")
        snapshots.append(
            {
                file.relative_to(root): file.read_bytes()
                for folder in (root / "public", root / "frozen")
                for file in folder.rglob("*")
                if file.suffix in {".json", ".fingerprint"}
            }
        )
    assert Path("public/export.manifest.json") in snapshots[0]
    assert snapshots[0] == snapshots[1]


def test_stale_sources_refresh_hybrid_and_incremental_export(site: Path) -> None:
    _export(site, "--fresh")
    config = site / "config/autodoc.yaml"
    frozen = site / "frozen"
    mount = next((frozen / "mounts").iterdir()).name

    def cached():
        return load_cached_autodoc_nodes(
            config_path=config, repo_root=site, frozen_dir=frozen, mount=mount
        )

    assert cached()
    marker = frozen / "autodoc.fingerprint"
    stamp = marker.stat().st_mtime_ns
    _export(site, "--incremental")
    assert marker.stat().st_mtime_ns == stamp
    _replace(site.parent / "src/sample/cache.py", "Original", "Modified")
    assert cached() is None
    _export(site, "--frozen", str(frozen))
    assert "Original example" in (site / "public/api/sample/cache/index.html").read_text()
    assert cached() is None
    registry = CatalogRegistry.from_config(
        site / "mounts.yaml",
        repo_root=site,
        autodoc_config=config,
        frozen_dir=frozen,
        serve_mode=ServeMode.HYBRID,
    )
    node = registry.get("/api/sample/cache/")
    assert node and "Modified example" in node.body_md
    _export(site, "--incremental")
    assert any("Modified example" in n.body_md for n in cached() or ())
    for suffix in ("html", "md", "txt"):
        assert "Modified example" in (site / f"public/api/sample/cache/index.{suffix}").read_text()
    marker.write_text("legacy\n")
    assert cached() is None
    _export(site)
    assert cached()
    config.unlink()
    _export(site, "--incremental")
    assert not marker.exists()
    assert "api/sample/cache" not in (site / "public/catalog.json").read_text()


def test_catalog_sorts_links_without_reordering_authored_text(site: Path) -> None:
    source = site.parent / "src/sample"
    links = []
    for name in ("zulu", "third", "bravo", "last", "alpha", "second", "charlie", "first"):
        (source / f"{name}.py").write_text(f'"""{name}."""')
        links.append(f"[{name}](/api/sample/{name}/)")
    (source / "cache.py").write_text('"""Cache.\n\n' + " ".join(links) + '"""')
    _export(site, "--fresh")
    catalog = json.loads((site / "public/catalog.json").read_bytes())
    page = next(p for p in catalog["pages"] if p["slug"] == "api/sample/cache")
    targets = [
        edge["target"]
        for edge in catalog["edges"]
        if edge["kind"] == "link" and edge["source"] == page["node_id"]
    ]
    assert len(targets) == len(links)
    assert targets == sorted(targets)
    assert " ".join(links) in page["body_md"]


def test_installed_source_is_hashed_without_import(
    site: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = site / ".venv/lib/site-packages/fixture_docs"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('raise RuntimeError("must not import")')
    module = package / "api.py"
    module.write_text('"""Original."""')
    monkeypatch.syspath_prepend(str(package.parent))
    config = site / "config/autodoc.yaml"
    config.write_text(
        'autodoc:\n  python:\n    source_dirs: ["@fixture_docs"]\n    exclude: ["*/.venv/*"]\n'
    )
    before = autodoc_fingerprint(config, repo_root=site)
    _replace(module, "Original", "Modified")
    assert autodoc_fingerprint(config, repo_root=site) != before
