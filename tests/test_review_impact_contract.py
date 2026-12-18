"""R1. What the current comparison tools can prove about two saved pages.

The Git fixture gives the IR service two real editions. Independent projections
hold the edition fixed except in the edition case, isolating the effect of the edit.
No fixture grants a workflow approval or changes any external repository.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from furatena.catalog.agent_contract_diff import diff_agent_contract_fixtures
from furatena.catalog.author_review import (
    AuthorReviewService,
    AuthorReviewTarget,
    MemoryReviewTransport,
    ReviewSubmission,
)
from furatena.catalog.author_store import source_revision
from furatena.catalog.content_ir_diff import diff_content_ir
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.export import catalog_graph, llms_full_txt, search_json
from furatena.catalog.loader import DocCatalog
from furatena.catalog.runtime import ServeConfig, ServeMode
from tests.support import copy_app_theme, parse_html, write_minimal_docs_yaml
from tests.test_edition_routing import _git

ROOT = Path(__file__).parent / "fixtures/review_impact"
CASES = json.loads((ROOT / "cases.json").read_text())
CANARY = "PrivateReviewCanary"
OLD = "1.0.0"
NEW = "latest"


def _pair(case):
    before = (ROOT / (case["page"] + ".md")).read_text()
    if case["kind"] == "scope":
        start = before.index(":::{warning}")
        end = before.index(":::{/step}", start)
        boundary = before.index("Start the dev server:", end)
        warning = before[start:end]
        after = before[:start] + before[end:boundary] + warning + before[boundary:]
        assert warning == after[after.index(":::{warning}") : after.index("Start the dev server:")]
        for source, line in zip((before, after), case["lines"], strict=True):
            assert source.splitlines()[line - 1] == ":::{warning}"
        return before, after
    if case["kind"] in {"default", "edition"}:
        return before, before
    old, new = case["edit"]
    assert before.count(old) == 1
    after = before.replace(old, new)
    if case["kind"] == "visibility":
        new = "visibility: private"
    for source, value, line in zip((before, after), (old, new), case["lines"], strict=True):
        assert source.count("\n", 0, source.index(value)) + 1 == line
    if case["kind"] == "visibility":
        after += f"\n{CANARY}\n"
    return before, after


def _editions(root: Path):
    remote = root / "remote"
    docs = remote / "docs"
    docs.mkdir(parents=True)
    _git(remote, "init", "-b", "main")
    for side in (0, 1):
        for slug, case in CASES.items():
            (docs / f"{slug}.md").write_text(_pair(case)[side])
        _git(remote, "add", "docs")
        _git(
            remote,
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.test",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            f"Snapshot {side}",
        )
        if not side:
            _git(remote, "tag", "v1.0.0")
    app = root / "app"
    app.mkdir()
    copy_app_theme(app, Path(__file__).parents[1] / "app")
    write_minimal_docs_yaml(app / "docs.yaml")
    (app / "docs.yaml").write_text(
        "mounts:\n  - id: docs\n    label: Docs\n    default: true\n"
        f"    source:\n      provider: git\n      repo: {remote}\n"
        "      ref: main\n      path: docs\n    editions:\n"
        "      source: tags\n      count: 1\n      aliases:\n"
        "        latest: latest\n        stable: 1.0.0\n"
        "      overrides:\n        1.0.0:\n          status: legacy\n"
    )
    return DocsApp.from_paths(
        app / "docs.yaml",
        repo_root=root,
        autodoc=False,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
    )


@pytest.fixture(scope="module")
def editions(tmp_path_factory):
    with pytest.MonkeyPatch.context() as env:
        for key in ("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
            env.setenv(key, "2000-01-01T00:00:00Z")
        return _editions(tmp_path_factory.mktemp("review"))


def _projection(root: Path, slug, case, side, app: DocsApp):
    root.mkdir()
    source = _pair(case)[side]
    (root / f"{slug}.md").write_text(source)
    edition = OLD if case["kind"] == "edition" and not side else NEW
    defaults = {"site": case["values"][side]} if case["kind"] == "default" else {}
    catalog = DocCatalog(
        root,
        mount="docs",
        autodoc=False,
        edition=edition,
        identity_meta=defaults,
        include_private=True,
    )
    pages = catalog_graph(catalog)["pages"]
    entries = search_json(catalog)["entries"]
    for entry in entries:
        entry["provenance"].pop("last_indexed_at", None)
    corpus = llms_full_txt(catalog)
    public = None
    if pages:
        node = catalog.get_by_slug(slug)
        assert node is not None
        page = pages[0]
        # Explicit allowlist. Exclude indexing timestamps and machine-local paths.
        public = {
            k: page.get(k)
            for k in ("node_id", "edition", "site", "title", "url", "body_md", "body_text")
        }
        html = (node.title, catalog.body_html(node))
        markdown = app._node_markdown(node)
    else:
        assert not entries and CANARY not in corpus
        html = markdown = None
    agent = {
        "fixture_version": 1,
        "profile": "public",
        "surfaces": {"catalog": [public] if public else [], "llms": corpus},
    }
    (root / "agent.json").write_text(json.dumps(agent, sort_keys=True))
    return {"html": html, "markdown": markdown, "search": entries, "agent": agent}


def _review(slug, case):
    service = AuthorReviewService(
        AuthorReviewTarget("example/docs", "main"), MemoryReviewTransport()
    )
    before, after = _pair(case)

    def submit(text):
        receipt = service.submit(
            ReviewSubmission(
                "example/docs",
                "main",
                f"docs/{slug}.md",
                slug,
                source_revision(text),
                text,
                "writer",
            )
        )
        assert receipt.ok and not receipt.opened_remotely and not receipt.merged
        assert receipt.source_revision == source_revision(text)
        return receipt

    old = submit(before)
    number = old.pull_number
    assert number is not None
    assert service.record_review(number, old.source_revision, reviewer="reader").allowed
    new = submit(after)
    assert new.pull_number == number
    current = service.read_preview(number, new.source_revision[7:], token=new.preview_token)
    assert current.status == "current" and current.source_text == after
    denied = service.read_preview(number, new.source_revision[7:], token="")
    assert denied.status == "unauthorized" and not denied.source_text
    gate = service.merge_gate(number)
    assert not gate.publishes
    if before != after:
        expired = service.read_preview(number, old.source_revision[7:], token=old.preview_token)
        assert expired.status == "invalid" and not expired.source_text
        assert not gate.allowed
    else:
        # Characterization only. A saved-page digest cannot attest a changed build.
        assert case["kind"] in {"edition", "default"}
        assert gate.allowed and old.preview_token == new.preview_token
    return gate.allowed


def _assert_meaning(slug, case, outputs, diff):
    old, new = outputs
    if slug == "visibility":
        assert diff["summary"]["status"] == "removed"
        assert diff["page"]["to"] is None
        assert new["html"] is None and new["markdown"] is None
        assert not new["agent"]["surfaces"]["catalog"] and not new["search"]
        assert CANARY not in json.dumps([outputs, diff])
        # Public evidence cannot distinguish withdrawal from deletion.
        assert case["values"] == ["public", "unknown"]
        return

    for side, out in enumerate(outputs):
        title, html = out["html"]
        doc = parse_html(html)
        page = out["agent"]["surfaces"]["catalog"][0]
        entry = out["search"][0]
        anchor = case["anchor"]
        if anchor != "unknown":
            assert doc.find(f".//*[@id='{anchor}']") is not None
            assert entry["sections"][0]["anchor"] == anchor
        if slug == "destination":
            target = case["edit"][side]
            assert [a.get("href") for a in doc.iter("a") if a.text == "API reference"] == [target]
            assert f"[API reference]({target})" in out["markdown"]
            assert target in out["agent"]["surfaces"]["llms"]
            assert diff["changes"][side]["identity"] == target
        elif slug == "warning":
            parents = [
                step.findtext("h2")
                for step in doc.iter("li")
                if step.find(".//aside[@data-fura-tone='warning']") is not None
            ]
            assert parents == [case["values"][side]]
            assert out["markdown"].count(":::{warning}") == 1
            assert (
                out["markdown"].split(":::{warning}")[0].rsplit(":::{step} ", 1)[1].splitlines()[0]
                == parents[0]
            )
            assert {item["identity"] for item in diff["changes"]} == {"step#2", "warning"}
        elif slug == "command":
            cmd = case["edit"][side]
            assert ["".join(block.itertext()).strip() for block in doc.iter("pre")] == [cmd]
            assert f"\n{cmd}\n" in out["markdown"]
            assert entry["sections"][0]["body"] == cmd
            assert f"\n{cmd}\n" in out["agent"]["surfaces"]["llms"]
        elif slug == "inherited":
            assert page["site"] == entry["provenance"]["site"] == case["values"][side]
        elif slug == "edition":
            assert page["edition"] == entry["edition"] == case["values"][side]
            assert (
                diff["page"][("from", "to")[side]]["url"] == ("/v1.0.0/edition/", "/edition/")[side]
            )
        elif slug == "title":
            assert (
                title
                == entry["title"]
                == page["title"]
                == case["edit"][side].removeprefix("title: ")
            )
            assert out["markdown"].startswith(f"# {title}\n")
        elif slug == "prose":
            assert case["edit"][side] in entry["sections"][0]["body"]

    if slug in {"reflow", "destination"}:

        def words(out):
            return " ".join("".join(parse_html(out["html"][1]).itertext()).split())

        assert words(old) == words(new)
    if slug in {"title", "edition", "inherited"}:
        assert old["html"][1] == new["html"][1]


def _observe(root, editions, slug):
    case = CASES[slug]
    paths = [root / "base", root / "candidate"]
    outputs = [_projection(path, slug, case, side, editions) for side, path in enumerate(paths)]
    ir = diff_content_ir(
        editions.catalog, mount="docs", slug=slug, from_edition=OLD, to_edition=NEW
    )
    assert ir["next_offset"] is None
    assert [f"{c['component']}:{c['change']}" for c in ir["changes"]] == case["ir"]
    agent = diff_agent_contract_fixtures(*(path / "agent.json" for path in paths))
    assert CANARY not in json.dumps(agent)
    assert agent["compatibility"]["required"] == (slug in {"edition", "visibility"})
    old, new = outputs
    changed = [key for key in ("html", "markdown", "search") if old[key] != new[key]]
    changed.extend(
        key
        for key in ("catalog", "llms")
        if old["agent"]["surfaces"][key] != new["agent"]["surfaces"][key]
    )
    assert changed == case["changed"]
    assert bool(agent["summary"]["changed"] or agent["summary"]["removed"]) == bool(
        {"catalog", "llms"}.intersection(changed)
    )
    _assert_meaning(slug, case, outputs, ir)
    return {
        "changed": changed,
        "ir": ir["summary"]["status"],
        "components": [c["identity"] for c in ir["changes"]],
        "compatibility": agent["compatibility"]["status"],
        "prior_approval_still_valid_for_source": _review(slug, case),
        "source_revisions": [source_revision(text) for text in _pair(case)]
        if slug != "visibility"
        else [source_revision(_pair(case)[0]), "unknown"],
    }


@pytest.mark.parametrize("slug", CASES)
def test_review_impact(tmp_path: Path, editions, slug: str) -> None:
    _observe(tmp_path, editions, slug)


def test_withdrawal_removes_public_downloads(tmp_path: Path) -> None:
    from furatena.catalog.static_export import StaticExportOptions, export_static_site
    from tests.support import write_inline_mounts

    for label, source in zip(("base", "candidate"), _pair(CASES["visibility"]), strict=True):
        root = tmp_path / label
        app = root / "app"
        docs = app / "content"
        docs.mkdir(parents=True)
        (docs / "visibility.md").write_text(source)
        (docs / "command.md").write_text(_pair(CASES["command"])[1])
        copy_app_theme(app, Path(__file__).parents[1] / "app")
        write_minimal_docs_yaml(app / "docs.yaml")
        write_inline_mounts(app / "docs.yaml", docs, mount_id="docs")
        preview = DocsApp.from_paths(
            app / "docs.yaml",
            repo_root=root,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, None, False, False),
        )
        output = root / "public"
        export_static_site(preview, StaticExportOptions(output_dir=output))
        assert (output / "command/index.html").is_file()
        for path in (
            "visibility/index.html",
            "visibility.md",
            "visibility/index.md",
            "visibility/index.txt",
        ):
            assert (output / path).is_file() == (label == "base")
        for path in ("catalog.json", "search.json", "llms-full.txt"):
            text = (output / path).read_text()
            assert CANARY not in text
            if path.endswith(".json"):
                assert ("visibility" in text) == (label == "base")


def test_public_history_does_not_authorize_the_latest_page(tmp_path: Path) -> None:
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.catalog.static_export import StaticExportOptions, export_static_site
    from furatena.catalog.visibility_audit import scan_visibility_leaks, visibility_canaries

    _editions(tmp_path)
    app = tmp_path / "app"
    frozen = tmp_path / "frozen"
    freeze_catalog(FreezeCatalogOptions(app / "docs.yaml", app, tmp_path, frozen, autodoc=False))
    preview = DocsApp.from_paths(
        app / "docs.yaml",
        repo_root=tmp_path,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    output = tmp_path / "public"
    export_static_site(preview, StaticExportOptions(output_dir=output, frozen_dir=frozen))
    prior = output / "v1.0.0"
    assert (prior / "visibility/index.html").is_file()
    assert (prior / "visibility.md").is_file()
    assert not (output / "visibility").exists()
    assert not (output / "visibility.md").exists()
    assert "uv add kida-templates\n" in (prior / "command.md").read_text()
    assert "uv add kida-templates --dev" in (output / "command.md").read_text()
    assert "data-fura-copy-code" not in (prior / "command/index.html").read_text()
    assert "data-fura-copy-code" in (output / "command/index.html").read_text()

    # A real leak alongside the allowed URL must still fail in the same file.
    protected = visibility_canaries(preview.catalog)
    page = prior / "visibility/index.html"
    original = page.read_text()
    assert 'data-fura-slug="visibility"' in original
    page.write_text(original + '<a href="visibility">current</a>')
    assert {f.artifact for f in scan_visibility_leaks(output, protected).findings} == {
        page.relative_to(output)
    }
    page.write_text(original)

    for path, leak in (
        (prior / "visibility/index.html", '<a href="/visibility/">current</a>'),
        (prior / "command.md", CANARY),
        (output / "catalog.json", '"docs:latest:visibility"'),
        (output / "channels.json", '"/v9.9.9/visibility/"'),
        (output / "edition-projection.json", '"/visibility.md"'),
    ):
        with path.open("a") as stream:
            stream.write(leak)
    report = scan_visibility_leaks(output, protected)
    assert {f.artifact.as_posix() for f in report.findings} == {
        "v1.0.0/visibility/index.html",
        "v1.0.0/command.md",
        "catalog.json",
        "channels.json",
        "edition-projection.json",
    }
