"""Offline mutations of the historical reader comparison."""

import hashlib
import json
import shutil
from email.message import Message
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def upgrade(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import reader_upgrade

    return reader_upgrade


def assert_authenticated_resolution(steps):
    (resolver,) = [
        step
        for step in steps
        if "reader_baselines.py --write build/reader-baselines.json" in step.get("run", "")
    ]
    assert resolver["env"]["GH_TOKEN"] == "${{ github.token }}"


def test_firefox_covers_every_library_once_per_snapshot(monkeypatch, upgrade) -> None:
    monkeypatch.delenv("FURA_INCLUDE_ARCHIVED_READERS", raising=False)
    from scripts.migrated_readers import PINS, SNAPSHOTS
    from scripts.reader_baselines import LIBRARIES
    from scripts.reader_journey import SEARCH

    assert set(SEARCH) == set(LIBRARIES)
    assert all(
        case.destination.split("#")[-1] and "#" in case.destination for case in SEARCH.values()
    )

    workflow = yaml.safe_load((ROOT / ".github/workflows/reader-upgrades.yml").read_text())
    events = workflow.get("on") or workflow[True]
    assert events["schedule"] and events["release"]["types"] == ["published"]
    assert "config/reader-baselines*.json" in events["pull_request"]["paths"]
    resolve = workflow["jobs"]["resolve"]["steps"]
    assert_authenticated_resolution(resolve)
    assert resolve[-1]["with"]["path"] == "build/reader-baselines.json"
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["firefox"]
    assert job["needs"] == "resolve"
    assert job["env"]["FURA_READER_MANIFEST"] == "build/reader-baselines.json"
    assert any(
        step.get("uses", "").startswith("actions/download-artifact@")
        and step["with"] == {"name": resolve[-1]["with"]["name"], "path": "build"}
        for step in job["steps"]
    )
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


@pytest.mark.parametrize(("workflow", "job"), [("pages", "release"), ("python-qualify", "qualify")])
def test_release_gates_use_live_manifest(workflow, job):
    data = yaml.safe_load((ROOT / f".github/workflows/{workflow}.yml").read_text())
    steps = data["jobs"][job]["steps"]
    (check,) = [step for step in steps if step.get("run") == "make ci-migrated-readers"]
    assert check["env"]["FURA_READER_WHEEL_DIR"] == "dist"
    assert check["env"]["FURA_READER_REPORT_DIR"] == "reader-reports"
    assert any(
        step.get("if") == "always()" and step.get("with", {}).get("path") == "reader-reports/"
        for step in steps[steps.index(check) + 1 :]
    )
    assert_authenticated_resolution(steps[: steps.index(check)])
    assert check["env"]["FURA_READER_MANIFEST"] == "build/reader-baselines.json"
    assert "GH_TOKEN" not in check["env"]
    assert any(step.get("with", {}).get("path") == "build/reader-baselines.json" for step in steps)
    target = (
        (ROOT / "Makefile").read_text().split("ci-migrated-readers:\n", 1)[1].split("\n\n", 1)[0]
    )
    assert target.index("scripts/reader_baselines.py --write") < target.index(
        "scripts/migrated_readers.py"
    )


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


@pytest.mark.parametrize("leaf", ["0.1.0", "index"])
def test_generated_markdown_links_require_the_same_published_download(pair, upgrade, leaf):
    old, new = pair
    url = f"/example/docs/{leaf}"
    for root, suffix in ((old, ".md"), (new, "/index.md")):
        (root / "export.manifest.json").write_text(
            json.dumps({"base_path": "/example", "site_url": "https://host/example"})
        )
        catalog = root / "catalog.json"
        data = json.loads(catalog.read_bytes())
        data["pages"].append({"node_id": "test", "url": url + "/", "title": "Test"})
        catalog.write_text(json.dumps(data))
        folder = root / "docs" / leaf
        folder.mkdir(parents=True)
        (folder / "index.md").write_text("# Child")
        (root / "docs" / f"{leaf}.md").write_text("# Parent" if leaf == "index" else "# Child")
        (folder / "index.html").write_text(
            '<aside id="fura-agent-discovery" hidden>'
            f'<a href="https://host{url}{suffix}" hx-boost="false">clean Markdown</a></aside>'
            f'<a href="https://host{url}.md">Authored</a>'
        )
        (root / "llms").mkdir()
        (root / "llms/example.txt").write_text(f"- [Test]({url}{suffix}): Summary")

    upgrade.compare_exports(old, new, version="0.8.3")
    for name, original, replacement in (
        ("llms/example.txt", "Summary", "Rewritten"),
        ("llms/example.txt", "/example/", "/different/"),
        (f"docs/{leaf}/index.html", "https://host", "https://other"),
        (f"docs/{leaf}/index.html", '.md">Authored', '/index.md">Authored'),
        (f"docs/{leaf}/index.md", "Child", "Wrong"),
        (f"docs/{leaf}.md", "# ", "Missing "),
    ):
        path = new / name
        text = path.read_text()
        path.write_text(text.replace(original, replacement))
        with pytest.raises(AssertionError):
            upgrade.compare_exports(old, new, version="0.8.3")
        path.write_text(text)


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


def test_python_download_only_accepts_additions_to_existing_class(upgrade):
    path = Path("api/example/index.md")
    header = "## `example.Widget`\n\nA widget.\n\n"
    original = header + "Args:\n    value: Original text.\n        Continued.\n\n"
    current = header + "\n**Args**\n\n- `value`: Original text.\n  Continued.\n\n\n"
    current += "```python\nWidget(value)\n```\n\n"
    example = "### `example.Widget.fetch`\n\nUse fetch()."
    upgrade._compare_download(path, original + example, current + example, version="0.8.4")
    for lost in ("Original text.", "Continued.", "Use fetch().", "Widget(value)"):
        with pytest.raises(AssertionError, match="downloadable"):
            upgrade._compare_download(
                path, original + example, (current + example).replace(lost, ""), version="0.8.4"
            )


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


@pytest.fixture
def baselines(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import reader_baselines

    return reader_baselines


def test_deployment_reads_use_only_the_workflow_token(baselines, monkeypatch):
    requests = []

    def capture(request, timeout):
        requests.append(request)
        return BytesIO(b'{"workflow_runs": []}')

    monkeypatch.setattr(baselines, "urlopen", capture)
    monkeypatch.setenv("GH_TOKEN", "read-only")
    monkeypatch.setenv("READER_WRITE_TOKEN", "app-secret")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert list(baselines.deployed_revisions("chirp")) == []
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert list(baselines.deployed_revisions("chirp")) == []
    api = requests.pop()
    assert api.get_header("Authorization") == "Bearer read-only"
    assert "Authorization" not in api.headers  # Redirects copy only ordinary headers.
    for url in (
        "https://pypi.org/pypi/furatena/json",
        "https://raw.githubusercontent.com/lbliii/chirp/main/site/publisher.in",
        "https://api.github.com.example.org/repos/lbliii/chirp",
    ):
        baselines.fetch(url)
    monkeypatch.delenv("GH_TOKEN")
    assert list(baselines.deployed_revisions("chirp")) == []
    assert all(not request.has_header("Authorization") for request in requests)


@pytest.mark.parametrize("filename", ["publisher.in", "publisher.txt"])
@pytest.mark.parametrize("status", [502, 503, 504])
def test_pinned_publisher_recovers_without_credentials(baselines, monkeypatch, filename, status):
    revision = "a" * 40
    raw = f"https://raw.githubusercontent.com/lbliii/milo-cli/{revision}/site/{filename}"
    alternate = (
        f"https://api.github.com/repos/lbliii/milo-cli/contents/site/{filename}?ref={revision}"
    )
    requests = []
    payload = b"furatena==0.8.6\n"

    def read(request, timeout):
        requests.append(request.full_url)
        assert not request.has_header("Authorization")
        if request.full_url == raw:
            raise HTTPError(raw, status, "unavailable", Message(), None)
        assert request.get_header("Accept") == "application/vnd.github.raw+json"
        return BytesIO(payload)

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GH_TOKEN", "read-only")
    monkeypatch.setenv("READER_WRITE_TOKEN", "app-secret")
    monkeypatch.setattr(baselines, "urlopen", read)
    monkeypatch.setattr(baselines.time, "sleep", lambda _: None)
    assert baselines.fetch(raw) == payload
    assert requests == [raw, raw, alternate]


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("chirp/main/site/publisher.txt", 503),
        (f"chirp/{'a' * 40}/site/docs.yaml", 503),
        (f"unknown/{'a' * 40}/site/publisher.in", 503),
        (f"chirp/{'a' * 40}/site/publisher.in", 404),
        (f"chirp/{'a' * 40}/site/publisher.txt", 403),
    ],
)
def test_publisher_recovery_stays_scoped(baselines, monkeypatch, path, status):
    raw = f"https://raw.githubusercontent.com/lbliii/{path}"
    requests = []

    def read(request, timeout):
        requests.append(request.full_url)
        raise HTTPError(raw, status, "unavailable", Message(), None)

    monkeypatch.setattr(baselines, "urlopen", read)
    monkeypatch.setattr(baselines.time, "sleep", lambda _: None)
    with pytest.raises(HTTPError) as error:
        baselines.fetch(raw)
    assert error.value.code == status
    assert requests == [raw] * (1 if status < 500 else 3)


def test_publisher_recovery_stops_at_final_attempt(baselines, monkeypatch):
    raw = f"https://raw.githubusercontent.com/lbliii/chirp/{'a' * 40}/site/publisher.txt"
    requests = []

    def read(request, timeout):
        requests.append(request.full_url)
        status = 503 if request.full_url == raw else 502
        raise HTTPError(request.full_url, status, "unavailable", Message(), None)

    monkeypatch.setattr(baselines, "urlopen", read)
    monkeypatch.setattr(baselines.time, "sleep", lambda _: None)
    with pytest.raises(HTTPError) as error:
        baselines.fetch(raw)
    assert error.value.code == 502
    assert len(requests) == 3


def test_recovered_lock_still_needs_review(baselines, monkeypatch):
    pin = baselines.load()["current"]["chirp"]

    def read(request, timeout):
        if request.full_url.startswith("https://api.github.com/"):
            return BytesIO(f"furatena=={pin.version}\nunreviewed==1.0\n".encode())
        if request.full_url.endswith("publisher.in"):
            return BytesIO(f"furatena[woff2]=={pin.version}\n".encode())
        raise HTTPError(request.full_url, 503, "unavailable", Message(), None)

    monkeypatch.setattr(baselines, "deployed_revisions", lambda name: [pin.revision])
    monkeypatch.setattr(baselines, "urlopen", read)
    monkeypatch.setattr(baselines.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match=r"review changed publisher\.txt dependencies"):
        baselines.resolve_site("chirp", baselines.load())


def test_reviewed_and_historical_manifests(baselines, tmp_path):
    pins = baselines.load()
    legacy = baselines.load(ROOT / "config/reader-baselines-legacy.json")
    assert set(legacy["current"]) == set(pins["current"])
    assert {pin.version for pin in legacy["current"].values()} == {"0.6.3"}
    assert {pin.version for pin in legacy["previous"].values()} == {"0.6.1", "0.6.2"}
    path = tmp_path / "bad.json"
    data = json.loads(baselines.DEFAULT.read_bytes())
    data["previous"]["chirp"] = data["current"]["chirp"]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="duplicate comparison"):
        baselines.load(path)
    del data["current"]["milo-cli"]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="all active libraries"):
        baselines.load(path)


def test_rollout_rotates_only_deployed_libraries(baselines, monkeypatch, tmp_path):
    def lock(version):
        return f"example==1.0.0\nfuratena=={version}\n".encode()

    def pin(revision, version):
        return baselines.Pin(
            revision * 40, version, hashlib.sha256(lock(version)).hexdigest(), version[-1] * 64
        )

    current, previous = pin("c", "0.6.5"), pin("d", "0.6.4")
    seed = {
        "current": dict.fromkeys(baselines.LIBRARIES, current),
        "previous": dict.fromkeys(baselines.LIBRARIES, previous),
    }
    updated = pin("a", "0.6.6")

    def fetch(url):
        if url.startswith("https://api.github.com/"):

            def run(sha, event="push", branch="main", status="success"):
                return {
                    "head_sha": sha * 40,
                    "event": event,
                    "head_branch": branch,
                    "conclusion": status,
                }

            runs = [
                run("f", "pull_request"),
                run("f", branch="feature"),
                run("f", status="failure"),
            ]
            if "/kida/" in url:
                runs.extend([run("a", "workflow_dispatch"), run("b")])
            runs.extend([run("c"), run("d")])
            return json.dumps({"workflow_runs": runs}).encode()
        assert url.startswith("https://raw.githubusercontent.com/lbliii/")
        version = {"a": "0.6.6", "b": "0.6.6", "c": "0.6.5", "d": "0.6.4"}[url.split("/")[-3][0]]
        return lock(version) if url.endswith(".txt") else f"furatena[woff2]=={version}\n".encode()

    monkeypatch.setattr(baselines, "fetch", fetch)
    monkeypatch.setattr(baselines, "wheel_digest", lambda v: v[-1] * 64)
    path = tmp_path / "run.json"
    original_load = baselines.load
    monkeypatch.setattr(baselines, "load", lambda *args: original_load(*args) if args else seed)
    monkeypatch.setattr("sys.argv", ["reader_baselines", "--write", str(path)])
    baselines.main()
    result = original_load(path)
    assert result["current"] == {**seed["current"], "kida": updated}
    assert result["previous"] == {**seed["previous"], "kida": current}
    monkeypatch.setattr("sys.argv", ["reader_baselines", "--check"])
    with pytest.raises(SystemExit, match="differ"):
        baselines.main()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("dependency", "review changed"),
        ("input", "disagrees"),
        ("wheel", "digest changed"),
        ("history", "two distinct"),
    ],
)
def test_resolution_fails_closed(baselines, monkeypatch, change, reason):
    lock = b"furatena==0.6.5\n"
    pin = baselines.Pin("a" * 40, "0.6.5", hashlib.sha256(lock).hexdigest(), "a" * 64)

    def fetch(url):
        if url.endswith(".in"):
            return b"furatena[woff2]==0.6.6" if change == "input" else b"furatena[woff2]==0.6.5"
        return lock + b"other==1.0.0\n" if change == "dependency" else lock

    monkeypatch.setattr(baselines, "deployed_revisions", lambda name: [pin.revision])
    monkeypatch.setattr(
        baselines, "wheel_digest", lambda v: ("b" if change == "wheel" else "a") * 64
    )
    monkeypatch.setattr(baselines, "fetch", fetch)
    with pytest.raises(ValueError, match=reason):
        baselines.resolve_site("chirp", {"current": {"chirp": pin}})


def test_partial_rollout_honors_wheels_reviewed_for_another_library(baselines, monkeypatch):
    lock = b"furatena==0.6.5\n"
    current = baselines.Pin("a" * 40, "0.6.5", hashlib.sha256(lock).hexdigest(), "b" * 64)
    updated = current._replace(version="0.6.6", wheel_sha256="c" * 64)
    monkeypatch.setattr(baselines, "deployed_revisions", lambda name: ["d" * 40])
    monkeypatch.setattr(baselines, "wheel_digest", lambda version: "e" * 64)
    monkeypatch.setattr(
        baselines,
        "fetch",
        lambda url: b"furatena[woff2]==0.6.6" if url.endswith(".in") else b"furatena==0.6.6\n",
    )
    with pytest.raises(ValueError, match="digest changed"):
        baselines.resolve_site("chirp", {"current": {"chirp": current, "kida": updated}})


def test_failed_discovery_leaves_previous_file_intact(baselines, monkeypatch, tmp_path):
    path = tmp_path / "existing.json"
    path.write_bytes(baselines.DEFAULT.read_bytes())
    monkeypatch.setattr("sys.argv", ["reader_baselines", "--write", str(path)])

    def offline(url):
        raise TimeoutError

    monkeypatch.setattr(baselines, "fetch", offline)
    with pytest.raises(TimeoutError):
        baselines.main()
    assert path.read_bytes() == baselines.DEFAULT.read_bytes()


def test_yanked_wheel_cannot_be_a_baseline(baselines, monkeypatch):
    file = {
        "filename": "furatena-0.6.6-py3-none-any.whl",
        "packagetype": "bdist_wheel",
        "digests": {"sha256": "b" * 64},
        "yanked": True,
    }
    monkeypatch.setattr(baselines, "fetch", lambda url: json.dumps({"urls": [file]}).encode())
    with pytest.raises(ValueError, match="published"):
        baselines.wheel_digest("0.6.6")


def test_current_reader_does_not_inherit_legacy_title_exception(pair, upgrade):
    old, new = pair
    for root in pair:
        (root / "api").mkdir()
    (old / "api/demo.md").write_text("# demo\n\n# `demo`\n\nbody")
    (new / "api/demo.md").write_text("# demo\n\nbody")
    with pytest.raises(AssertionError, match="downloadable"):
        upgrade.compare_exports(old, new, version="0.6.5")


def test_missing_document_uses_exported_recovery_but_missing_asset_does_not(tmp_path, upgrade):
    from types import SimpleNamespace

    from scripts.migrated_readers import _serve

    (tmp_path / "404.html").write_text("Recovery")
    callbacks = {}
    _serve(SimpleNamespace(route=callbacks.__setitem__), tmp_path, "zoomies")

    def request(kind):
        result = {}
        callbacks["**/*"](
            SimpleNamespace(
                request=SimpleNamespace(
                    url="https://reader.test/zoomies/missing", resource_type=kind
                ),
                fulfill=result.update,
            )
        )
        return result

    assert request("document") == {"status": 404, "path": tmp_path / "404.html"}
    assert request("script") == {"status": 404, "body": ""}


@pytest.mark.parametrize(
    "name", ["chirp", "kida", "milo-cli", "patitas", "pounce", "rosettes", "zoomies"]
)
def test_live_verification_requires_both_browsers(upgrade, monkeypatch, tmp_path, name):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from scripts import reader_live

    (tmp_path / "deployment.json").write_text(json.dumps({"library": name}))
    browsers = {
        name: SimpleNamespace(name=name, version=name, close=lambda: None)
        for name in ("chromium", "webkit")
    }
    engines = SimpleNamespace(
        **{name: SimpleNamespace(name=name, launch=lambda b=b: b) for name, b in browsers.items()}
    )
    monkeypatch.setattr(reader_live, "sync_playwright", lambda: nullcontext(engines))
    files = {"": "abc", "404.html": "def"}
    monkeypatch.setattr(reader_live, "expected_files", lambda *_: (files, "docs/"))
    monkeypatch.setattr(reader_live, "wait_for_pages", lambda *_: None)
    monkeypatch.setattr(reader_live, "exercise", lambda *_: None)
    seen = []

    def verify(library, browser, base, out, report, **kwargs):
        assert library == name
        assert base == f"https://lbliii.github.io/{name}/"
        assert kwargs == {"files": files}
        seen.append(browser.name)
        if browser.name == "webkit":
            raise AssertionError("unstable click")

    monkeypatch.setattr(reader_live, "verify_journey", verify)
    with pytest.raises(AssertionError, match="unstable click"):
        reader_live.verify(name, tmp_path)
    assert seen == ["chromium", "webkit"]
    assert json.loads((tmp_path / "verification.json").read_text())["passed"] is False


def _write_routes(root: Path, routes: list[dict[str, object]]) -> None:
    (root / "routes.json").write_text(
        json.dumps({"schema_version": 1, "route_count": len(routes), "routes": routes})
    )


def test_added_nav_fragments_are_allowed(pair, upgrade) -> None:
    old, new = pair
    docs = {"path": "/example/docs/", "methods": ["GET"]}
    fragment = {"path": "/_nav/{lang}/sidebar.html", "methods": ["GET"]}
    for root in (old, new):
        _write_routes(root, [docs])
    _write_routes(new, [docs, fragment])
    nav = new / "_nav" / "en"
    nav.mkdir(parents=True)
    (nav / "sidebar.html").write_text('<a href="/example/docs/">Guide</a>')
    upgrade.compare_exports(old, new, version="0.6.1")


def test_removed_nav_fragment_still_fails(pair, upgrade) -> None:
    old, new = pair
    docs = {"path": "/example/docs/", "methods": ["GET"]}
    fragment = {"path": "/_nav/{lang}/sidebar.html", "methods": ["GET"]}
    _write_routes(old, [docs, fragment])
    _write_routes(new, [docs])
    with pytest.raises(AssertionError, match="routes"):
        upgrade.compare_exports(old, new, version="0.6.1")
    _write_routes(old, [docs])
    for root in (old, new):
        (root / "_nav" / "en").mkdir(parents=True, exist_ok=True)
    (old / "_nav" / "en" / "sidebar.html").write_text("nav")
    with pytest.raises(AssertionError, match="Changed html paths"):
        upgrade.compare_exports(old, new, version="0.6.1")


def test_added_non_nav_file_or_changed_route_still_fails(pair, upgrade) -> None:
    old, new = pair
    docs = {"path": "/example/docs/", "methods": ["GET"]}
    for root in (old, new):
        _write_routes(root, [docs])
    (new / "extra.html").write_text("extra")
    with pytest.raises(AssertionError, match="Changed html paths"):
        upgrade.compare_exports(old, new, version="0.6.1")
    (new / "extra.html").unlink()
    _write_routes(new, [{"path": "/example/docs/", "methods": ["GET", "HEAD"]}])
    with pytest.raises(AssertionError, match="routes"):
        upgrade.compare_exports(old, new, version="0.6.1")


def test_sidebar_ids_and_links_moved_into_nav_fragment_are_allowed(pair, upgrade) -> None:
    old, new = pair
    sidebar = '<nav id="docs-sidebar"><a href="/example/docs/next/">Next</a></nav>'
    (old / "index.html").write_text((old / "index.html").read_text() + sidebar)
    (new / "index.html").write_text(
        (new / "index.html").read_text()
        + '<aside data-fura-nav-src="/_nav/en/sidebar.html"></aside>'
    )
    (new / "_nav" / "en").mkdir(parents=True)
    (new / "_nav" / "en" / "sidebar.html").write_text(sidebar)
    upgrade.compare_exports(old, new, version="0.6.1")
    # A sidebar link that is in neither the page nor its fragment is still a loss.
    (new / "_nav" / "en" / "sidebar.html").write_text('<nav id="docs-sidebar"></nav>')
    with pytest.raises(AssertionError, match="changed link"):
        upgrade.compare_exports(old, new, version="0.6.1")


def test_discovery_replacements_must_match_real_titles(upgrade) -> None:
    def pill(q: str, label: str) -> str:
        return f'<a class="search-discovery__pill" href="/site/search?q={q}">{label}</a>'

    authored = '<a href="/site/search?q=htmx">Our topic</a>'
    old = authored + "".join(pill(q, q) for q in ("htmx", "installation", "streaming"))
    current = pill("API+guide", "API guide")
    assert upgrade._compare_discovery(old, current, {"API guide"}) == authored
    for invalid in (
        "",
        pill("missing", "missing"),
        pill("missing", "API guide"),
        current.replace("/site/", "/other/"),
    ):
        with pytest.raises(AssertionError):
            upgrade._compare_discovery(old, invalid, {"API guide"})


def test_legacy_nested_fence_only_allows_verified_page_prefixes(tmp_path, upgrade):
    (tmp_path / "export.manifest.json").write_text('{"base_path":"/project"}')
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/index.html").write_text("Docs")
    before = (
        "[Before](/docs/)\n````md\n   ```sh\n[Example](/docs/)\n[a]: /docs/\n````\n"
        "See [Docs](/docs/) and [Other](/missing/).\n"
    )
    after = before.replace("[Docs](/docs/)", "[Docs](/project/docs/)")
    path = Path("guide/index.md")
    upgrade._compare_download(path, before, after, version="0.6.11", released=tmp_path)
    for changed in (
        after.replace("See ", "Read "),
        after.replace("/project/docs/", "/project/else/"),
        after.replace("[Example](/docs/)", "[Example](/project/docs/)"),
        after.replace("[Before](/docs/)", "[Before](/project/docs/)"),
        after.replace("[a]: /docs/", "[a]: /project/docs/"),
        after.replace("/missing/", "/project/missing/"),
    ):
        with pytest.raises(AssertionError, match="changed downloadable content"):
            upgrade._compare_download(path, before, changed, version="0.6.11", released=tmp_path)
    for version in ("0.6.12", "0.7.0"):
        with pytest.raises(AssertionError, match="changed downloadable content"):
            upgrade._compare_download(path, before, after, version=version, released=tmp_path)


def test_legacy_prefix_repair_preserves_verified_section(tmp_path, upgrade):
    old, new = tmp_path / "old", tmp_path / "new"
    for root in (old, new):
        (root / "docs").mkdir(parents=True)
        (root / "docs/index.html").write_text('<h2 id="set_highlighter">API</h2>')
    (old / "export.manifest.json").write_text('{"base_path":"/project"}')
    before = "````md\n```sh\n````\nSee [API](/docs/#set_highlighter)"
    after = before.replace("/docs/", "/project/docs/")

    def check(text):
        upgrade._compare_download(
            Path("guide/index.md"), before, text, version="0.6.11", released=old, candidate=new
        )

    check(after)
    with pytest.raises(AssertionError, match="changed downloadable content"):
        check(after.replace("#set_highlighter", "#other"))
    for root in (new, old):
        page = root / "docs/index.html"
        html = page.read_text()
        page.write_text("<h2>API</h2>")
        with pytest.raises(AssertionError, match="changed downloadable content"):
            check(after)
        page.write_text(html)


def test_wiki_example_upgrade_requires_source_and_code_on_both_sides(tmp_path, upgrade):
    old = tmp_path / "released/output/public"
    new = tmp_path / "candidate/output/public"
    source = tmp_path / "released/site/content/doc.md"
    source.parent.mkdir(parents=True)
    source.write_text("Use `[[example]]`.")
    for root, sample in ((old, "[Example](/docs/example/)"), (new, "[[example]]")):
        (root / "doc").mkdir(parents=True)
        (root / "doc/index.html").write_text(f"<code>{sample}</code>")

    def check() -> None:
        upgrade._compare_download(
            Path("doc/index.md"),
            "Use `[Example](/docs/example/)`.",
            "Use `[[example]]`.",
            version="0.6.11",
            released=old,
            candidate=new,
        )

    check()
    for artifact in (source, new / "doc/index.html", old / "doc/index.html"):
        previous = artifact.read_text()
        artifact.write_text("<p>[[example]]</p>" if artifact != source else "Different example.")
        with pytest.raises(AssertionError, match="changed downloadable content"):
            check()
        artifact.write_text(previous)


@pytest.mark.parametrize("version", ["0.6.11", "0.7.0"])
def test_historical_python_signature_must_match_source_and_highlighted_code(
    tmp_path, upgrade, version
):
    old = tmp_path / "released/output/public"
    new = tmp_path / "candidate/output/public"
    source = tmp_path / "released/site/content/api.md"
    source.parent.mkdir(parents=True)
    before = "Send = Callable[Dict[Str, Any](/docs/dict[str, Any/), Awaitable[None]]"
    after = "Send = Callable[[dict[str, Any]], Awaitable[None]]"
    source.write_text(f"```python\n{after}\n```")
    for root, signature in ((old, before), (new, after)):
        (root / "api").mkdir(parents=True)
        marked = signature.replace("[", '<span class="syntax-punctuation">[</span>')
        (root / "api/index.html").write_text(f"<pre><code>{marked}</code></pre>")
    upgrade._compare_download(
        Path("api.md"),
        before,
        after,
        version=version,
        released=old,
        candidate=new,
    )
    with pytest.raises(AssertionError, match="changed downloadable content"):
        upgrade._compare_download(
            Path("api.md"),
            before,
            after.replace("Any", "int"),
            version=version,
            released=old,
            candidate=new,
        )


def test_api_markdown_may_add_direct_submodule_links(upgrade) -> None:
    before = "# sample\n\nPublic API.\n"
    after = before + "\n## Modules\n\n- [sample.cache](/api/sample/cache/)\n"
    upgrade._compare_download(Path("api/sample/index.md"), before, after, version="0.10.2")
    with pytest.raises(AssertionError, match="changed downloadable content"):
        upgrade._compare_download(
            Path("api/sample/index.md"),
            before,
            after.replace("Public API.", "Changed."),
            version="0.10.2",
        )


@pytest.mark.parametrize(
    ("version", "args"),
    [
        ("0.6.11", ["export", "--fresh"]),
        ("0.7.0", ["build", "--full"]),
        ("0.10.0", ["build", "--full"]),
        (None, ["build", "--full"]),
    ],
)
def test_reader_build_uses_the_deployed_cli(version, args):
    from scripts.migrated_readers import _build_args

    assert _build_args(version) == args


def test_reader_exercises_backlinks_even_if_docs_index_has_none():
    from scripts.migrated_readers import _backlink_route

    pages = [{"slug": "docs", "backlinks": []}, {"slug": "api", "backlinks": ["/"]}]
    with pytest.raises(AssertionError, match="incoming links"):
        _backlink_route(pages)
    pages.append({"slug": "docs/get-started", "backlinks": ["/docs/"]})
    assert _backlink_route(pages) == "docs/get-started/"
    pages[0]["backlinks"] = ["/"]
    assert _backlink_route(pages) == "docs/"


def test_upgrade_only_allows_the_new_read_only_backlinks_route(pair, upgrade) -> None:
    old, new = pair
    docs = {"path": "/example/docs/", "methods": ["GET"]}
    fragment = {
        "path": "/_backlinks/{lang}/{rest:path}",
        "methods": ["GET"],
        "handler": "backlinks_fragment",
        "response_contract": "html-document",
    }
    _write_routes(old, [docs])
    _write_routes(new, [fragment, docs])
    upgrade.compare_exports(old, new, version="0.8.5")
    for change in (
        {"methods": ["POST"]},
        {"path": "/_backlinks/admin"},
        {"handler": "other"},
        {"response_contract": "json"},
    ):
        _write_routes(new, [dict(fragment, **change), docs])
        with pytest.raises(AssertionError, match="routes"):
            upgrade.compare_exports(old, new, version="0.8.5")
    _write_routes(old, [fragment, docs])
    _write_routes(new, [docs])
    with pytest.raises(AssertionError, match="routes"):
        upgrade.compare_exports(old, new, version="0.8.5")
