"""Installed-site checks are independent of packaged Furatena questions."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from furatena.catalog.site_evals import SiteOptions, run_site_evals
from furatena.cli.main import run_command


def write(path, **changes):
    case = {
        "id": "connect",
        "question": "How do I connect?",
        "edition": "2.8",
        "targets": ["/connect/#client"],
        "required": ["link"],
        **changes,
    }
    path.write_text(json.dumps({"version": 1, "cases": [case]}))
    return path


def test_empty_required_selection_and_invalid_case(tmp_path):
    file = write(tmp_path / "questions.json")
    args = ["evals", "--questions", str(file)]
    result = run_command(args)
    assert result and not result.ok
    assert result.data["coverage"]["link"] == dict(selected=1, exercised=0, skipped=1, failed=0)
    for bad in (["--category", "missing"], ["--include-private"]):
        failure = run_command([*args, *bad])
        assert failure and failure.exit_code
    for fields in (
        {"abstain": True},
        {"targets": ["//other/path"]},
        {"required": []},
        {"targets": []},
        {"required": ["example"], "example": "../secret.md"},
    ):
        write(file, **fields)
        invalid = run_command(args)
        assert invalid and not invalid.ok and "case 1" in invalid.summary
    raw = json.loads(write(file).read_text())
    raw["cases"] *= 2
    file.write_text(json.dumps(raw))
    duplicate = run_command(args)
    assert duplicate and "duplicate id" in duplicate.summary


@pytest.mark.parametrize(
    "html",
    [
        '<div id="client"></div><h2 id="client">Connect</h2>',
        '<h2 id="client">Connect</h2><h3 id="client">Another</h3>',
        '<h2 hidden id="client">Connect</h2>',
        '<section hidden><section></section><h2 id="client">Connect</h2></section>',
        '<template><h2 id="client">Connect</h2></template>',
        '<noscript><h2 id="client">Connect</h2></noscript>',
    ],
)
def test_static_check_rejects_unusable_fragments_and_accepts_repair(tmp_path, html):
    file = write(tmp_path / "questions.json")
    args = ["evals", "--questions", str(file), "--public-dir", str(tmp_path / "public")]
    missing = run_command(args)
    assert missing and not missing.ok and "--public-dir" in missing.diagnostics[0].message
    page = tmp_path / "public/connect/index.html"
    page.parent.mkdir(parents=True)
    page.write_text(html)
    broken = run_command(args)
    assert broken and broken.exit_code == 2 and broken.data["coverage"]["link"]["failed"] == 1
    page.write_text(
        '<template><h2 id="client">Template</h2></template>'
        '<div hidden><div></div></div><input hidden><h2 id="client">Connect</h2>'
    )
    repaired = run_command(args)
    assert repaired and repaired.ok


def test_heading_and_output_are_independent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    guide = Path("guide.md")
    guide.write_text("```python\nprint(2)\n```\n\n```output\n3\n```\n")
    page = Path("public/connect/index.html")
    page.parent.mkdir(parents=True)
    page.write_text('<h2 id="client">Connect</h2>')
    file = write(Path("questions.json"), example="guide.md", optional=["example", "search"])
    args = ["evals", "--questions", str(file), "--public-dir", "public"]
    result = run_command(args)
    assert result and result.ok and result.data["coverage"]["example"]["skipped"] == 1
    Path("before.json").write_text(json.dumps(result.to_dict()))
    args += ["--run-reviewed", "guide.md", "--baseline", "before.json"]
    broken = run_command(args)
    assert broken and not broken.ok
    case = broken.data["site_cases"][0]
    assert case["before"]["example"]["status"] == "skipped"
    assert case["checks"]["example"]["status"] == "failed"
    assert case["checks"]["link"]["status"] == "passed"
    guide.write_text(guide.read_text().replace("\n3\n", "\n2\n"))
    fixed = run_command(args)
    assert fixed and fixed.ok
    page.write_text('<h2 id="changed">New</h2>')
    renamed = run_command(args)
    assert renamed and not renamed.ok and renamed.data["coverage"]["link"]["failed"] == 1


@pytest.fixture
def preview():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/manual/old":
                self.send_response(302)
                self.send_header("Location", "/manual/connect/#client")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if "unusable" in self.path:
                self.wfile.write(
                    b'<h2 id="duplicate">Connect</h2><span id="duplicate"></span>'
                    b'<h2 id="invisible" style="display:none">Connect</h2>'
                )
                return
            if "empty" in self.path:
                self.wfile.write(b'<div class="empty">No matches</div>')
                return
            self.wfile.write(
                b'<a class="match" href="old">First</a>'
                if "find" in self.path
                else b'<h2 id="client">Connect</h2>'
            )

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/manual"
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.browser
@pytest.mark.browser_full
def test_live_check_rejects_duplicate_and_invisible_headings(tmp_path, preview):
    for anchor in ("duplicate", "invisible"):
        file = write(tmp_path / "questions.json", targets=[f"/unusable/#{anchor}"])
        result = run_site_evals(file, SiteOptions(preview=preview))
        assert not result["ok"]
        assert "unique ID" in result["site_cases"][0]["checks"]["link"]["reason"]


@pytest.mark.browser
@pytest.mark.browser_full
def test_search_on_another_host_with_prefix_and_redirect(tmp_path, preview):
    file = write(
        tmp_path / "questions.json", required=["search"], targets=["/other/", "/connect/#client"]
    )
    options = SiteOptions(
        preview=preview, search_path="/find?q={question}", result_selector=".match"
    )
    result = run_site_evals(file, options)
    assert result["ok"], result
    match = result["site_cases"][0]["checks"]["search"]
    assert match["first"] == "old" and match["url"] == "/connect/#client"
    for targets in [["/wrong/"], ["/connect/#missing"]]:
        write(file, required=["search"], targets=targets)
        assert not run_site_evals(file, options)["ok"]

    raw = json.loads(file.read_text())
    del raw["cases"][0]["targets"]
    raw["cases"][0]["abstain"] = True
    file.write_text(json.dumps(raw))
    for selector, expected in [(".match", True), ("not-a-valid[", False)]:
        opts = SiteOptions(
            preview=preview,
            search_path="/empty?q={question}",
            result_selector=selector,
            empty_selector=".empty",
        )
        assert run_site_evals(file, opts)["ok"] is expected


@pytest.mark.parametrize(
    "mode", ["valid", "stale", "wrong", "unavailable", "private", "refusal", "unexpected"]
)
def test_reader_evidence(tmp_path, monkeypatch, mode):
    def tool(origin, name, args):
        if mode == "unavailable":
            raise OSError("private data")
        if mode == "refusal":
            return {"status": "unanswered"}
        if name == "ask_docs":
            assert args["edition"] == "2.8"
            return {
                "node_id": "a",
                "status": "answered",
                "edition": "3.1" if mode == "wrong" else "2.8",
                "url": "/connect/#client",
                "passage": "private data" if mode == "private" else "start",
                "revision": "abc",
            }
        assert args == {"node_id": "a", "revision": "abc"}
        if mode == "private":
            return {"status": "unavailable"}
        return {
            "edition": "2.8",
            "url": "/connect/",
            "status": "current",
            "revision": "def" if mode == "stale" else "abc",
            "markdown": "start",
        }

    monkeypatch.setattr("furatena.catalog.reader_client.reader_tool", tool)
    file = write(tmp_path / "questions.json", required=["agent"])
    if mode in ("unavailable", "refusal", "unexpected"):
        raw = json.loads(file.read_text())
        del raw["cases"][0]["targets"]
        raw["cases"][0]["abstain"] = True
        file.write_text(json.dumps(raw))
    result = run_site_evals(file, SiteOptions(reader="https://example.com"))
    assert result["ok"] == (mode in ("valid", "refusal"))
    assert "private data" not in json.dumps(result)
