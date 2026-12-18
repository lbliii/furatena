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


def test_next_action_for_info_warning_and_error() -> None:
    from chirp.contracts import ContractIssue, Severity

    info_issue = ContractIssue(
        Severity.INFO, "middleware_chain", "Resolved middleware chain", owner=Owner.APP
    )
    info_diag = from_chirp_issue(info_issue)
    assert info_diag.next_action is None
    assert "next_action" not in info_diag.to_dict()

    warn_app = from_chirp_issue(
        ContractIssue(Severity.WARNING, "dead", "Unused template", owner=Owner.APP)
    )
    assert warn_app.next_action == "Fix the dead contract and rerun fura check."

    err_app = from_chirp_issue(
        ContractIssue(Severity.ERROR, "route_link", "Broken link", owner=Owner.APP)
    )
    assert err_app.next_action == "Fix the route link contract and rerun fura check."

    warn_fw = from_chirp_issue(
        ContractIssue(Severity.WARNING, "dead", "Unused template", owner=Owner.FRAMEWORK)
    )
    assert warn_fw.next_action == "This comes from Furatena's own files, not your site."


def test_minimal_starter_check_has_no_fix_instruction_for_info(tmp_path) -> None:
    site = _init(tmp_path, "minimal")
    payload = _check(site)
    assert payload["data"]["error_count"] == 0
    assert payload["data"]["warning_count"] == 0
    for diag in payload["diagnostics"]:
        if diag["severity"] == "info":
            assert not str(diag.get("next_action") or "").startswith("Fix ")
