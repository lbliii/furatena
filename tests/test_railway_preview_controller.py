"""Railway preview control is sealed, exact-SHA, and fail-closed."""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from furatena.catalog.railway_preview_controller import (
    ControllerConfig,
    PreviewControllerError,
    RailwayCLI,
    _environment_config,
    _guard_preview_writes,
    _preview_environment_name,
    _redact,
    _trusted_pull_request,
    configure_preview,
    verify_removal,
)

SHA = "a" * 40
TOKEN = "review-token-" + "x" * 40


def _open_pull() -> dict[str, Any]:
    return {
        "html_url": "https://github.com/owner/repo/pull/424",
        "state": "open",
        "draft": False,
        "head": {"sha": SHA, "repo": {"full_name": "owner/repo"}},
        "user": {"type": "User"},
    }


def _config() -> ControllerConfig:
    return ControllerConfig(
        project_id="project-1",
        service_id="service-1",
        repository="owner/repo",
        pr_number=424,
        expected_sha=SHA,
        review_url="https://github.com/owner/repo/pull/424",
        timeout_seconds=1,
        poll_seconds=0.01,
    )


class FakeRailway:
    def __init__(
        self,
        *,
        observed_sha: str = SHA,
        status: str = "SUCCESS",
        preview_has_service: bool = True,
        mutate_production: bool = False,
        production_commit: str = "c" * 40,
    ) -> None:
        self.observed_sha = observed_sha
        self.status = status
        self.preview_has_service = preview_has_service
        self.mutate_production = mutate_production
        self.production_commit = production_commit
        self.calls: list[tuple[tuple[str, ...], Mapping[str, object] | None]] = []
        self.deployment_lists = 0
        self.production_reads = 0

    def __call__(
        self,
        arguments: Sequence[str],
        input_payload: Mapping[str, object] | None,
    ) -> Any:
        call = tuple(arguments)
        self.calls.append((call, input_payload))
        if call[0] == "status":
            environment_name = call[call.index("--environment") + 1]
            if environment_name == "production":
                self.production_reads += 1
                branch = (
                    "feature/escaped-preview"
                    if self.mutate_production and self.production_reads > 1
                    else "main"
                )
                commit = SHA if branch != "main" else self.production_commit
                return _status_payload(
                    environment_id="production-1",
                    environment_name="production",
                    branch=branch,
                    commit=commit,
                )
            services = (
                {
                    "edges": [
                        {
                            "node": {
                                "id": "instance-1",
                                "serviceId": "service-1",
                            }
                        }
                    ]
                }
                if self.preview_has_service
                else {"edges": []}
            )
            return {
                "environments": {
                    "edges": [
                        {
                            "node": {
                                "id": "environment-1",
                                "name": "repo-pr-424",
                                "serviceInstances": services,
                            }
                        }
                    ]
                }
            }
        if call[:2] == ("environment", "edit"):
            return {"success": True}
        if call[0] == "redeploy":
            return {"success": True}
        if call[:2] == ("deployment", "list"):
            self.deployment_lists += 1
            if self.deployment_lists == 1:
                return [
                    {
                        "id": "deployment-1",
                        "status": "FAILED",
                        "createdAt": "2026-07-14T10:00:00Z",
                        "meta": {"commitHash": self.observed_sha},
                    }
                ]
            return [
                {
                    "id": "deployment-2",
                    "status": self.status,
                    "createdAt": "2026-07-14T10:01:00Z",
                    "meta": {"commitHash": self.observed_sha},
                }
            ]
        if call[:2] == ("domain", "list"):
            return {
                "domains": [
                    {
                        "domain": "pr-424.example.test",
                        "syncStatus": "ACTIVE",
                    }
                ]
            }
        raise AssertionError(call)


def _status_payload(
    *, environment_id: str, environment_name: str, branch: str, commit: str
) -> dict[str, object]:
    return {
        "environments": {
            "edges": [
                {
                    "node": {
                        "id": environment_id,
                        "name": environment_name,
                        "serviceInstances": {
                            "edges": [
                                {
                                    "node": {
                                        "id": "instance-1",
                                        "serviceId": "service-1",
                                        "source": {"repo": "owner/repo", "image": None},
                                        "latestDeployment": {
                                            "id": "production-deployment",
                                            "meta": {
                                                "repo": "owner/repo",
                                                "branch": branch,
                                                "commitHash": commit,
                                            },
                                        },
                                    }
                                }
                            ]
                        },
                    }
                }
            ]
        }
    }


class Publisher:
    def __init__(self, *, ready_ok: bool = True) -> None:
        self.calls: list[dict[str, object]] = []
        self.ready_ok = ready_ok

    def __call__(self, **values: object) -> Mapping[str, object]:
        self.calls.append(values)
        if values["state"] == "ready" and not self.ready_ok:
            return {"state": "failed", "ok": False}
        return {
            "state": values["state"],
            "ok": values["state"] != "failed",
        }


def test_missing_railway_environment_does_not_block_the_pull_request() -> None:
    class MissingEnvironment(FakeRailway):
        def __call__(
            self,
            arguments: Sequence[str],
            input_payload: Mapping[str, object] | None,
        ) -> Any:
            call = tuple(arguments)
            self.calls.append((call, input_payload))
            if call[0] == "status":
                return {"environments": {"edges": []}}
            raise AssertionError(call)

    now = {"t": 0.0}

    def clock() -> float:
        return now["t"]

    def sleep(seconds: float) -> None:
        now["t"] += seconds

    publisher = Publisher()
    result = configure_preview(
        _config(),
        preview_token=TOKEN,
        railway=MissingEnvironment(),
        publish=publisher,
        sleep=sleep,
        clock=clock,
    )

    assert result is None
    assert [call["state"] for call in publisher.calls] == ["building", "skipped"]
    remediation = publisher.calls[-1]["remediation"]
    assert isinstance(remediation, str)
    assert "Railway workspace" in remediation
    assert "does not block the pull request" in remediation

    required = Publisher()
    with pytest.raises(PreviewControllerError, match="Railway GitHub App"):
        configure_preview(
            replace(_config(), require_environment=True),
            preview_token=TOKEN,
            railway=MissingEnvironment(),
            publish=required,
            sleep=sleep,
            clock=clock,
        )
    assert [call["state"] for call in required.calls] == ["building", "failed"]
    message = required.calls[-1]["remediation"]
    assert isinstance(message, str)
    assert _preview_environment_name(_config()) in message
    assert "github.com/owner/repo/settings/installations" in message
    assert "reopen the PR once" in message
    assert "cannot create the environment" in message
    assert TOKEN not in message


def test_controller_seals_token_and_publishes_only_exact_sha() -> None:
    railway = FakeRailway()
    publisher = Publisher()

    result = configure_preview(
        _config(),
        preview_token=TOKEN,
        railway=railway,
        publish=publisher,
    )

    assert result is not None and result.deployment_id == "deployment-2"
    assert not any(call[0] == "redeploy" for call, _ in railway.calls)
    assert [call["state"] for call in publisher.calls] == ["building", "ready"]
    assert railway.calls[0][0] == (
        "status",
        "--project",
        "project-1",
        "--environment",
        "repo-pr-424",
        "--json",
    )
    assert all(call[0] != "link" for call, _payload in railway.calls)
    edit = next(payload for call, payload in railway.calls if call[:2] == ("environment", "edit"))
    assert edit is not None
    variables = edit["services"]["service-1"]["variables"]  # type: ignore[index]
    assert variables["FURA_PREVIEW_AUTH_TOKEN"] == {"value": TOKEN, "isSealed": True}
    assert variables["FURA_PREVIEW_SHA"] == {"value": SHA, "isSealed": False}
    assert all(TOKEN not in " ".join(call) for call, _payload in railway.calls)


class PreviewSequence(FakeRailway):
    """Repeat the last observation once the scripted deployment list runs out."""

    def __init__(self, *observations: tuple[str, str]) -> None:
        super().__init__()
        self.observations = observations

    def __call__(self, arguments: Sequence[str], input_payload: Mapping[str, object] | None) -> Any:
        result = super().__call__(arguments, input_payload)
        if tuple(arguments[:2]) == ("deployment", "list"):
            index = min(self.deployment_lists, len(self.observations)) - 1
            result[0]["id"], result[0]["status"] = self.observations[index]
        return result


def test_preview_waits_for_first_boot_and_uses_the_edit_build() -> None:
    railway = PreviewSequence(
        ("first", "DEPLOYING"),
        ("first", "FAILED"),
        ("first", "FAILED"),
        ("configured", "BUILDING"),
        ("configured", "SUCCESS"),
    )
    result = configure_preview(_config(), preview_token=TOKEN, railway=railway, publish=Publisher())
    assert result is not None and result.deployment_id == "configured"
    assert [call[0] for call, _ in railway.calls if call[0] != "status"] == [
        "deployment",
        "deployment",
        "environment",
        "deployment",
        "deployment",
        "deployment",
        "domain",
    ]


def test_preview_only_requests_one_rebuild_if_edit_starts_none() -> None:
    railway = PreviewSequence(("existing", "SUCCESS"))
    now = 0.0

    def advance(seconds: float) -> None:
        nonlocal now
        now += seconds
        if any(call[0] == "redeploy" for call, _ in railway.calls):
            railway.observations = (("rebuilt", "SUCCESS"),)

    result = configure_preview(
        replace(_config(), poll_seconds=10, timeout_seconds=120),
        preview_token=TOKEN,
        railway=railway,
        publish=Publisher(),
        sleep=advance,
        clock=lambda: now,
    )
    assert result is not None and result.deployment_id == "rebuilt"
    rebuilds = [call for call, _ in railway.calls if call[0] == "redeploy"]
    assert len(rebuilds) == 1 and "--from-source" in rebuilds[0]
    assert now >= 20


def test_stalled_first_boot_never_rotates_the_token() -> None:
    railway = PreviewSequence(("first", "DEPLOYING"))
    with pytest.raises(PreviewControllerError, match="initial deployment"):
        configure_preview(
            replace(_config(), timeout_seconds=0.02),
            preview_token=TOKEN,
            railway=railway,
            publish=Publisher(),
        )
    assert not any(call[0] in {"environment", "redeploy"} for call, _ in railway.calls)


@pytest.mark.parametrize("before_edit", [True, False])
def test_head_change_stops_the_next_preview_write(before_edit: bool) -> None:
    railway = PreviewSequence(("initial", "DEPLOYING"), ("initial", "FAILED"))
    stale = {**_open_pull(), "head": {"repo": {"full_name": "owner/repo"}, "sha": "b" * 40}}
    pulls = iter([stale] if before_edit else [_open_pull(), stale])
    now = 0.0

    def advance(seconds: float) -> None:
        nonlocal now
        now += seconds

    with pytest.raises(PreviewControllerError, match="no longer"):
        configure_preview(
            replace(_config(), poll_seconds=10, timeout_seconds=120),
            preview_token=TOKEN,
            railway=_guard_preview_writes(railway, _config(), lambda: next(pulls)),
            publish=Publisher(),
            sleep=advance,
            clock=lambda: now,
        )
    edits = [call for call, _ in railway.calls if call[0] == "environment"]
    assert len(edits) == (0 if before_edit else 1)
    assert not any(call[0] == "redeploy" for call, _ in railway.calls)


def test_failed_edit_build_does_not_trigger_another_build() -> None:
    railway = FakeRailway(status="FAILED")
    with pytest.raises(PreviewControllerError, match="ended in failed"):
        configure_preview(
            _config(),
            preview_token=TOKEN,
            railway=railway,
            publish=Publisher(),
        )
    assert not any(call[0] == "redeploy" for call, _ in railway.calls)


def test_controller_rejects_a_superseded_provider_deployment() -> None:
    railway = FakeRailway(observed_sha="b" * 40)
    publisher = Publisher()

    with pytest.raises(PreviewControllerError, match="superseded"):
        configure_preview(
            _config(),
            preview_token=TOKEN,
            railway=railway,
            publish=publisher,
        )

    assert [call["state"] for call in publisher.calls] == ["building", "failed"]
    assert all(call["state"] != "ready" for call in publisher.calls)


def test_controller_fails_before_mutation_when_preview_service_is_missing() -> None:
    railway = FakeRailway(preview_has_service=False)
    publisher = Publisher()

    with pytest.raises(PreviewControllerError, match="duplicate the base service"):
        configure_preview(
            _config(),
            preview_token=TOKEN,
            railway=railway,
            publish=publisher,
        )

    assert all(call[:2] != ("environment", "edit") for call, _payload in railway.calls)
    assert all(call[0] != "redeploy" for call, _payload in railway.calls)


def test_controller_fails_if_production_leaves_main() -> None:
    railway = FakeRailway(mutate_production=True)
    publisher = Publisher()

    with pytest.raises(PreviewControllerError, match="must remain deployed"):
        configure_preview(
            _config(),
            preview_token=TOKEN,
            railway=railway,
            publish=publisher,
        )

    assert [call["state"] for call in publisher.calls] == ["building", "failed"]


def test_controller_fails_if_production_received_the_pr_head() -> None:
    railway = FakeRailway(production_commit=SHA)

    with pytest.raises(PreviewControllerError, match="received the pull-request head"):
        configure_preview(
            _config(),
            preview_token=TOKEN,
            railway=railway,
            publish=Publisher(),
        )


def test_cli_rejects_source_link_operations_without_running_them(tmp_path: Path) -> None:
    cli = RailwayCLI(cwd=tmp_path)

    with pytest.raises(PreviewControllerError, match="sealed preview command set"):
        cli(("service", "source", "connect", "--repo", "owner/repo"), None)


def test_redaction_happens_before_diagnostic_truncation() -> None:
    diagnostic = "x" * 490 + TOKEN + "tail"

    assert TOKEN not in _redact(diagnostic, (TOKEN,))
    assert "[REDACTED]" in _redact(diagnostic, (TOKEN,))


def test_redaction_removes_provider_credentials_without_explicit_values() -> None:
    provider_token = "github_" + "pat_" + "secret123"
    diagnostic = (
        f'{{"registryCredentials":{{"password":"{provider_token}"}},'
        '"Authorization":"Bearer-sensitive"}'
    )

    redacted = _redact(diagnostic, ())

    assert provider_token not in redacted
    assert "Bearer-sensitive" not in redacted
    assert redacted.count("[REDACTED]") == 2


def test_conformance_failure_is_not_overwritten_by_generic_failure() -> None:
    publisher = Publisher(ready_ok=False)

    with pytest.raises(PreviewControllerError, match="conformance"):
        configure_preview(
            _config(),
            preview_token=TOKEN,
            railway=FakeRailway(),
            publish=publisher,
        )

    assert [call["state"] for call in publisher.calls] == ["building", "ready"]


def test_environment_config_has_only_one_sealed_value() -> None:
    payload = _environment_config(_config(), TOKEN)
    variables = payload["services"]["service-1"]["variables"]  # type: ignore[index]

    assert {key for key, value in variables.items() if value["isSealed"]} == {
        "FURA_PREVIEW_AUTH_TOKEN"
    }
    assert variables["FURA_PREVIEW_PR_NUMBER"]["value"] == "424"


def test_preview_environment_name_matches_railway_pr_naming() -> None:
    config = _config()

    assert _preview_environment_name(config) == "repo-pr-424"


def test_trusted_pr_requires_current_internal_nonbot_head() -> None:
    payload = _open_pull()
    assert _trusted_pull_request(payload, "owner/repo", SHA) == payload["html_url"]
    with pytest.raises(PreviewControllerError, match="ready"):
        _trusted_pull_request({**payload, "draft": True}, "owner/repo", SHA)

    payload["head"] = {"sha": "b" * 40, "repo": {"full_name": "owner/repo"}}
    with pytest.raises(PreviewControllerError, match="no longer"):
        _trusted_pull_request(payload, "owner/repo", SHA)


def _closed() -> Mapping[str, Any]:
    return {"state": "closed", "head": {"sha": SHA}}


@pytest.mark.parametrize(
    "detail,removed",
    [
        ('Environment "repo-pr-424" not found.', True),
        ('Environment "repo-pr-42" not found.', False),
        ("Unauthorized", False),
        ("", False),
    ],
)
def test_cleanup_requires_positive_provider_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    detail: str,
    removed: bool,
) -> None:
    publisher = Publisher()
    calls = []

    def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, int(bool(detail)), "{}", detail)

    monkeypatch.setattr(subprocess, "run", run)

    def check() -> None:
        verify_removal(
            _config(), railway=RailwayCLI(cwd=tmp_path), read_pull=_closed, publish=publisher
        )

    if removed:
        check()
    else:
        with pytest.raises(PreviewControllerError):
            check()
    assert [call["state"] for call in publisher.calls] == ["removed" if removed else "failed"]
    assert calls == [
        ["railway", "status", "--project", "project-1", "--environment", "repo-pr-424", "--json"]
    ]


def test_running_preview_cannot_be_reported_as_removed() -> None:
    publisher = Publisher()
    railway = FakeRailway()
    times = iter([0.0, 0.5, 1.0])
    with pytest.raises(PreviewControllerError, match="still lists"):
        verify_removal(
            _config(),
            railway=railway,
            read_pull=_closed,
            publish=publisher,
            clock=lambda: next(times),
            sleep=lambda _: None,
        )
    assert [call[0][0] for call in railway.calls] == ["status", "status"]
    assert [call["state"] for call in publisher.calls] == ["failed"]


@pytest.mark.parametrize("head,draft", [(SHA, False), ("b" * 40, True)])
def test_stale_cleanup_cannot_replace_another_report(head: str, draft: bool) -> None:
    publisher = Publisher()
    railway = FakeRailway()
    with pytest.raises(PreviewControllerError, match="Stale"):
        verify_removal(
            _config(),
            railway=railway,
            publish=publisher,
            read_pull=lambda: {"state": "open", "draft": draft, "head": {"sha": head}},
        )
    assert not publisher.calls
    assert not railway.calls


def test_reopened_during_cleanup_preserves_current_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publisher = Publisher()
    pulls = iter([_closed(), {"state": "open", "draft": False, "head": {"sha": SHA}}])

    def missing(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            command,
            1,
            "",
            'Environment "repo-pr-424" not found.\nRun `railway environment` to connect to an environment.',
        )

    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(PreviewControllerError, match="Stale"):
        verify_removal(
            _config(),
            railway=RailwayCLI(cwd=tmp_path),
            publish=publisher,
            read_pull=lambda: next(pulls),
        )
    assert not publisher.calls
