"""A fresh site reports nothing the site author cannot fix."""

from __future__ import annotations

from pathlib import Path

from furatena.catalog.diagnostics import Diagnostic, Owner, from_chirp_issue
from furatena.cli.main import run_command


def _init(tmp_path: Path, starter: str) -> Path:
    site = tmp_path / starter
    assert int(run_command(["init", str(site), "--starter", starter, "--json"]).exit_code) == 0
    return site


def _check(site: Path, *extra: str) -> dict:
    result = run_command(["--app-root", str(site), "check", "--json", *extra])
    return result.to_dict()


def test_fresh_starters_show_no_warnings_or_infos_about_packaged_files(tmp_path) -> None:
    for starter in ("minimal", "api-portal", "multi-mount", "governed-preview"):
        site = _init(tmp_path, starter)
        payload = _check(site)
        shown = [
            d
            for d in payload["diagnostics"]
            if d["severity"] in {"warning", "info"} and d.get("owner", "app") != "app"
        ]
        assert shown == [], starter
        assert payload["data"]["warning_count"] == 0, starter


def test_all_owners_shows_framework_findings_with_their_owner(tmp_path) -> None:
    site = _init(tmp_path, "minimal")
    default = _check(site)
    everything = _check(site, "--all-owners")
    framework = [d for d in everything["diagnostics"] if d.get("owner") == "framework"]
    assert framework, "packaged templates should still be checked for Furatena's own CI"
    assert everything["data"]["warning_count"] > default["data"]["warning_count"]
    assert default["data"]["framework_finding_count"] == len(
        [d for d in everything["diagnostics"] if d.get("owner") != "app"]
    )


def test_adapter_keeps_chirp_owner() -> None:
    from chirp.contracts import ContractIssue, Severity

    issue = ContractIssue(
        Severity.WARNING, "dead", "unused", template="views/page.html", owner=Owner.FRAMEWORK
    )
    diagnostic = from_chirp_issue(issue)
    assert isinstance(diagnostic, Diagnostic)
    assert diagnostic.owner is Owner.FRAMEWORK
    assert diagnostic.to_dict()["owner"] == "framework"


def test_no_duplicate_chirp_issue_mapping_remains() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "furatena"
    banner = (root / "catalog" / "dev_banner.py").read_text(encoding="utf-8")
    check = (root / "cli" / "commands" / "check.py").read_text(encoding="utf-8")
    assert "Fix the Chirp" not in banner
    assert "Fix the Chirp" not in check
    assert "ServeStartupDiagnostic" not in banner
