"""Regression coverage for catalog publication, site isolation and framework lifecycles."""

import asyncio
import os
import re
import sys
from pathlib import Path

import pytest
import yaml
from chirp.app.lifecycle import single_worker_lifespan
from chirp.testing import TestClient

from furatena.catalog.access import AccessRole, AccessSubject
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.export import catalog_graph
from furatena.catalog.mcp import FuraMCPServer, MCPAccessPolicy
from furatena.catalog.registry import CatalogRegistry, MountConfig
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.sources import MountSourceConfig
from furatena.catalog.static_export import StaticExportOptions, export_static_site
from furatena.catalog.watch import SourceWatcher
from furatena.cli.main import run_command


def init_site(root: Path) -> None:
    run_command(["init", str(root), "--name", "Boundary audit"])


def load_site(root: Path) -> DocsApp:
    return DocsApp.from_paths(
        root / "docs.yaml",
        repo_root=root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, lazy_html=False, auto_reload=False),
        author_subject=AccessSubject.from_values(actor="fixture-author", roles=[AccessRole.ADMIN]),
    )


def edit_via_mcp(docs: DocsApp, old: str, new: str) -> None:
    server = FuraMCPServer(docs, include_private=True, policy=MCPAccessPolicy(allow_private=True))
    target = {"target": "docs/get-started"}
    read = server.call_tool("author_read_source", target)
    assert not read["isError"]
    result = server.call_tool(
        "author_apply_edit",
        dict(
            **target,
            old_text=old,
            new_text=new,
            source_revision=read["structuredContent"]["source_revision"],
            confirmed=True,
            dry_run=False,
        ),
    )
    assert not result["isError"], result["structuredContent"]


async def save_in_studio(docs: DocsApp, source: str) -> None:
    client = TestClient(docs.app)
    studio = await client.get("/docs/_author/studio?slug=docs/get-started")
    csrf = re.search(r'<meta name="csrf-token" content="([^"]+)">', studio.text)
    revision = re.search(r'name="source_revision" value="([^"]+)"', studio.text)
    assert csrf and revision
    headers = {
        "Cookie": studio.header("Set-Cookie").split(";", 1)[0],
        "X-CSRF-Token": csrf.group(1),
    }
    saved = await client.post(
        "/docs/_author/studio/save",
        headers=headers,
        data={
            "slug": "docs/get-started",
            "mode": "edit",
            "source": source,
            "source_revision": revision.group(1),
        },
    )
    assert saved.status in (200, 303)


@pytest.mark.parametrize("transport", ["mcp", "studio"])
def test_successful_edit_publishes_cross_mount_backlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, transport: str
) -> None:
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    root = tmp_path / "site"
    init_site(root)
    more = root / "more"
    more.mkdir()
    (more / "target.md").write_text("---\ntitle: Target\n---\n# Target\n")
    config = root / "docs.yaml"
    mounts = yaml.safe_load(config.read_text())
    mounts.setdefault(
        "mounts",
        [{"id": "docs", "label": "Documentation", "content_root": "content", "default": True}],
    ).append(dict(id="more", label="More", url_prefix="/more/", content_root="more"))
    config.write_text(yaml.safe_dump(mounts))

    path = root / "content/docs/get-started.md"
    old = "Audit link placeholder."
    new = "[Target](/more/target/)"
    path.write_text(path.read_text() + "\n" + old + "\n")
    docs = load_site(root)

    def backlinks(app: DocsApp) -> list[str]:
        pages = catalog_graph(app.catalog)["pages"]
        target = next(page for page in pages if page["url"] == "/more/target/")
        return [ref["href"] for ref in target["backlinks"]]

    assert backlinks(docs) == []
    if transport == "mcp":
        edit_via_mcp(docs, old, new)
    else:
        asyncio.run(save_in_studio(docs, path.read_text().replace(old, new)))
    assert new in path.read_text()
    node = docs.catalog.get("/docs/get-started/")
    assert any(link.href == "/more/target/" for link in node.content_ir.links)
    target = docs.catalog.get("/more/target/")
    assert [ref["href"] for ref in docs.catalog.backlinks_for(target)] == ["/docs/get-started/"]
    live = backlinks(docs)
    rebuilt = backlinks(load_site(root))
    assert rebuilt == ["/docs/get-started/"]
    assert live == rebuilt
    generation = docs.catalog.generation
    hints = docs.catalog.invalidation_hints("docs/get-started")
    assert hints
    assert not docs.catalog.apply_source_changes([path])
    assert docs.catalog.generation == generation
    assert docs.catalog.invalidation_hints("docs/get-started") == hints

    if transport == "mcp":
        edit_via_mcp(docs, new, old)
    else:
        asyncio.run(save_in_studio(docs, path.read_text().replace(new, old)))
    assert backlinks(docs) == backlinks(load_site(root)) == []


@pytest.mark.parametrize("reverse", [False, True])
def test_one_watch_batch_refreshes_both_mounts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reverse: bool
) -> None:
    # Supply one deterministic filesystem notification batch without a polling thread.
    watchers = []
    monkeypatch.setattr(SourceWatcher, "start", lambda watcher: watchers.append(watcher))
    mounts = []
    for name in ("alpha", "beta"):
        path = tmp_path / name
        path.mkdir()
        ext = ".md" if name == "alpha" else ".markdown"
        (path / f"entry{ext}").write_text(f"---\ntitle: Old {name}\n---\n# Old {name}\n")
        mounts.append(
            MountConfig(
                name,
                name,
                path,
                url_prefix=f"/{name}/",
                default=name == "alpha",
                source=MountSourceConfig(
                    extensions=frozenset({ext}), format_map={ext: "patitas-markdown"}
                ),
            )
        )
    catalog = CatalogRegistry(
        tuple(reversed(mounts)) if reverse else tuple(mounts),
        repo_root=tmp_path,
        app_root=tmp_path,
        autodoc=False,
        auto_reload=True,
        workers=1,
    )
    (watcher,) = watchers
    for mount in mounts:
        (source,) = mount.content_root.glob("entry.*")
        source.write_text(f"---\ntitle: Updated {mount.id}\n---\n# Updated {mount.id}\n")
        watcher.note_dirty(source)
    generation = catalog.generation
    with catalog.read_snapshot():
        assert catalog.refresh_if_stale()
        assert catalog.generation == generation
        assert [catalog.get(f"/{m.id}/entry/").title for m in mounts] == ["Old alpha", "Old beta"]
    assert catalog.generation == generation + 1
    assert not catalog.refresh_if_stale()
    assert catalog.generation == generation + 1
    actual = [catalog.get(f"/{mount.id}/entry/").title for mount in mounts]
    assert actual == ["Updated alpha", "Updated beta"]


def test_watcher_retries_overlapping_mounts_and_removes_deleted_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    watchers = []
    monkeypatch.setattr(SourceWatcher, "start", lambda watcher: watchers.append(watcher))
    outer = tmp_path / "content"
    inner = outer / "nested"
    inner.mkdir(parents=True)
    catalog = CatalogRegistry(
        (
            MountConfig("outer", "Outer", outer, url_prefix="/outer/", default=True),
            MountConfig("inner", "Inner", inner, url_prefix="/inner/"),
        ),
        repo_root=tmp_path,
        auto_reload=True,
        autodoc=False,
        workers=1,
    )
    (watcher,) = watchers
    source = inner / "entry.md"
    source.write_text("---\ntitle: Shared\n---\n# Shared\n")
    watcher._rescan()
    before = catalog.generation

    def fail_write(*args):
        raise OSError("fixture index unavailable")

    with monkeypatch.context() as failure:
        failure.setattr(catalog._link_index, "_write", fail_write)
        with pytest.raises(OSError, match="fixture index unavailable"):
            catalog.refresh_if_stale()
    assert catalog.generation == before
    urls = ("/outer/nested/entry/", "/inner/entry/")
    assert all(catalog.get(url) is None for url in urls)
    assert catalog.refresh_if_stale()
    assert all(catalog.get(url).title == "Shared" for url in urls)
    assert catalog.generation == before + 1
    source.unlink()
    watcher._rescan()
    assert catalog.refresh_if_stale()
    assert all(catalog.get(url) is None for url in urls)
    assert not catalog.refresh_if_stale()


def test_catalog_keeps_its_own_rewrites_after_another_site_opens(tmp_path: Path) -> None:
    def create(name: str) -> DocsApp:
        root = tmp_path / name
        init_site(root)
        with (root / "docs.yaml").open("a") as config:
            config.write("\nrewrites: rewrites.yaml\n")
        (root / "rewrites.yaml").write_text(f"prefixes:\n  - from: /chirp/\n    to: /{name}/\n")
        target = root / "content" / name / "example.md"
        target.parent.mkdir(parents=True)
        target.write_text("---\ntitle: Example\n---\n# Example\n")
        with (root / "content/docs/get-started.md").open("a") as source:
            source.write("\n[Guide](/chirp/example/)\n")
        return load_site(root)

    def html(app: DocsApp) -> str:
        return app.catalog.body_html(app.catalog.get("/docs/get-started/"))

    first = create("first")
    assert 'href="/first/example/"' in html(first)
    second = create("second")
    assert 'href="/second/example/"' in html(second)
    edit_via_mcp(first, "[Guide]", "[Guide updated]")
    for app, name in ((first, "first"), (second, "second")):
        target = app.catalog.get(f"/{name}/example/")
        assert [ref["href"] for ref in app.catalog.backlinks_for(target)] == ["/docs/get-started/"]
    assert 'href="/first/example/"' in html(first)


@pytest.mark.parametrize("failure", ["startup", "shutdown"])
def test_export_releases_app_on_worker_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    monkeypatch.setenv("CHIRP_SKIP_CONTRACT_CHECKS", "1")
    root = tmp_path / "site"
    init_site(root)

    def events_for(driver: str) -> list[str]:
        docs = load_site(root)
        observed = []
        docs.app.on_startup(lambda: observed.append("app startup"))
        docs.app.on_shutdown(lambda: observed.append("app shutdown"))

        def hook(phase: str) -> None:
            observed.append(f"worker {phase}")
            if phase == failure:
                raise RuntimeError(f"fixture worker {phase} failed")

        docs.app.on_worker_startup(lambda: hook("startup"))
        docs.app.on_worker_shutdown(lambda: hook("shutdown"))

        async def run_chirp() -> None:
            async with single_worker_lifespan(docs.app):
                pass

        with pytest.raises(RuntimeError, match=f"fixture worker {failure} failed"):
            if driver == "chirp":
                asyncio.run(run_chirp())
            else:
                export_static_site(docs, StaticExportOptions(output_dir=output))
        return observed

    output = tmp_path / "export"
    output.mkdir()
    (output / "sentinel").write_text("previous export")
    expected = events_for("chirp")
    assert expected == [
        "app startup",
        "worker startup",
        *(["worker shutdown"] if failure == "shutdown" else []),
        "app shutdown",
    ]
    assert events_for("export") == expected
    assert [p.name for p in output.iterdir()] == ["sentinel"]
    assert (output / "sentinel").read_text() == "previous export"


def test_in_process_check_isolates_apps_and_sibling_imports(tmp_path: Path) -> None:
    before = sys.path.copy()
    pythonpath = os.environ.get("PYTHONPATH")
    route_counts = []
    for count in (1, 2):
        root = tmp_path / str(count)
        init_site(root)
        (root / "audit_app_fixture.py").write_text(
            "from chirp import App\nfrom audit_routes_fixture import routes\n"
            "def create_app():\n    app = App()\n    routes(app)\n    return app\n"
        )
        (root / "audit_routes_fixture.py").write_text(
            "def routes(app):\n"
            + "".join(
                f"    @app.route('/route-{n}')\n    def route_{n}(): return 'ok'\n"
                for n in range(count)
            )
        )
        args = ["--app-root", str(root), "check"]
        result = run_command([*args, "audit_app_fixture:create_app", "--json"])
        assert result.ok
        route_counts.append(result.data["chirp_routes_checked"])
        with pytest.raises(AttributeError, match="missing"):
            run_command([*args, "audit_app_fixture:missing"])
        assert run_command([*args, "--content-only"]).ok
        assert sys.path == before
        assert os.environ.get("PYTHONPATH") == pythonpath
        assert "audit_app_fixture" not in sys.modules
        assert "audit_routes_fixture" not in sys.modules
    assert route_counts[1] == route_counts[0] + 1

    (root / "invalid_catalog_app.py").write_text(
        "from furatena.catalog.exceptions import CatalogConfigError\n"
        "raise CatalogConfigError('Invalid docs configuration', path='docs.yaml', operation='load')\n"
    )
    failure = run_command([*args, "invalid_catalog_app"])
    assert failure.exit_code == 3
    assert failure.diagnostics[0].rule_id == "fura.config"
    assert failure.diagnostics[0].source_path == "docs.yaml"
    assert sys.path == before
