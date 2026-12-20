"""The automatic Pages audit and central stack checks share the public-only contract."""

import importlib.util
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / ".github/actions/afdocs"
SPEC = importlib.util.spec_from_file_location("afdocs_action", ACTION / "score.py")
assert SPEC and SPEC.loader
score = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(score)
SITE = "https://docs.example.org/project"


def test_selects_a_stable_public_sample_from_our_mounts_only(monkeypatch):
    def fetch(url):
        if url == SITE + "/sitemap.xml":
            urls = [
                SITE + "/sitemaps/docs.xml",
                SITE + "/sitemaps/../elsewhere.xml",
                "https://other.test/sitemaps/docs.xml",
                SITE + "-copy/sitemaps/docs.xml",
            ]
            return ET.fromstring(
                '<sitemapindex xmlns="'
                + score.NS[1:-1]
                + '">'
                + "".join(f"<sitemap><loc>{loc}</loc></sitemap>" for loc in urls)
                + "</sitemapindex>"
            )
        assert url == SITE + "/sitemaps/docs.xml"
        paths = [
            "/api/",
            "/docs/reference/",
            "/docs/get-started/quickstart/",
            "/docs/",
            "/",
            "/docs/about/architecture/",
            "/docs/get-started/installation/",
            "/docs/get-started/",
            "/docs/",
            "/%2e%2e/other/",
            "/unrelated.xml",
        ]
        return ET.fromstring(
            '<urlset xmlns="'
            + score.NS[1:-1]
            + '">'
            + "".join(f"<url><loc>{SITE}{path}</loc></url>" for path in paths)
            + "</urlset>"
        )

    monkeypatch.setattr(score, "sitemap", fetch)
    assert score.discover(SITE) == [
        "/",
        "/docs/",
        "/docs/get-started/installation/",
        "/docs/get-started/quickstart/",
        "/docs/about/architecture/",
        "/docs/reference/",
    ]


def test_small_site_uses_only_real_pages_and_rejects_wrong_origin(monkeypatch):
    tree = ET.fromstring(
        f'<urlset xmlns="{score.NS[1:-1]}"><url><loc>{SITE}/start/</loc></url></urlset>'
    )
    monkeypatch.setattr(score, "sitemap", lambda _: tree)
    assert score.discover(SITE) == ["/start/"]
    with pytest.raises(ValueError, match="No public pages"):
        score.discover(SITE + "-another")


@pytest.mark.parametrize(
    "path", ["//elsewhere.test/", "/../", "/%2e%2e/", "/?draft=1", "/path,/", "/%5c/"]
)
def test_custom_paths_cannot_leave_the_deployment(path, tmp_path):
    with pytest.raises(ValueError, match="paths"):
        score.audit(SITE, [path], tmp_path / "no.json")


def test_keeps_raw_findings_but_rejects_incomplete_or_wrong_results(monkeypatch, tmp_path):
    report = {
        "url": SITE,
        "testedPages": 1,
        "samplingStrategy": "curated",
        "scoring": {"overall": 96},
        "summary": {"error": 0, "total": 2},
        "results": [
            {
                "id": "http-status-codes",
                "status": "pass",
                "details": {"pageResults": [{"url": SITE + "/"}]},
            },
            {"id": "content-negotiation", "status": "fail"},
        ],
    }

    def run(cmd, **kwargs):
        assert cmd[:4] == ["npx", "--yes", "afdocs@0.18.7", "check"]
        assert cmd[cmd.index("--urls") + 1] == SITE + "/"
        return subprocess.CompletedProcess(cmd, 1, stdout=json.dumps(report).encode())

    path = tmp_path / "evidence.json"
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(
        sys, "argv", ["score", SITE + "/", "--paths", "/", "--minimum", "96", "--output", str(path)]
    )
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    score.main()
    assert json.loads(path.read_bytes()) == report
    report["scoring"]["overall"] = 95
    with pytest.raises(SystemExit, match="below"):
        score.main()
    report["results"][0]["details"]["pageResults"][0]["url"] = SITE + "/other/"
    with pytest.raises(ValueError, match="different set"):
        score.main()
    report["summary"]["error"] = 1
    with pytest.raises(ValueError, match="errored"):
        score.main()


def test_every_active_library_and_plume_has_a_floor_and_retained_evidence(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts.reader_baselines import LIBRARIES

    workflow = yaml.safe_load((ROOT / ".github/workflows/stack-agent-score.yml").read_text())
    assert (workflow.get("on") or workflow[True])["schedule"]
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["score"]
    rows = job["strategy"]["matrix"]["include"]
    assert sorted(row["site"] for row in rows) == sorted((*LIBRARIES, "plume"))
    assert all(row["minimum"] >= 95 for row in rows)
    assert job["strategy"]["fail-fast"] is False
    assert job["steps"][1]["uses"] == "./.github/actions/afdocs"
    action = yaml.safe_load((ACTION / "action.yml").read_text())
    upload = action["runs"]["steps"][-1]
    assert "always()" in upload["if"] and upload["uses"].startswith("actions/upload-artifact@")
    original = yaml.safe_load((ROOT / ".github/workflows/agent-score.yml").read_text())
    assert original["env"]["AFDOCS_VERSION"] == score.VERSION


def test_equal_scores_cannot_mask_an_index_or_content_regression(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts.check_stack_scores import BASELINE, regressions

    baseline = json.loads(BASELINE.read_text())
    checks = baseline["channels"]["static"]["checks"]
    report = {
        "specUrl": baseline["spec_url"],
        "results": [{"id": k, "status": v} for k, v in checks.items()],
    }
    assert not regressions("kida", report)
    coverage = next(c for c in report["results"] if c["id"] == "llms-txt-coverage")
    coverage["status"] = "fail"
    assert regressions("kida", report) == ["llms-txt-coverage regressed from warn to fail"]
    assert not regressions("pounce", report)
    report["results"].pop()
    assert regressions("pounce", report)
