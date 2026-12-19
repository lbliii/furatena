"""Railway deployment must preserve the frozen, free-threaded production shape."""

from __future__ import annotations

import re
import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest

from furatena.catalog.docs_app import _server_keep_alive_timeout, _server_workers

REPO = Path(__file__).resolve().parents[1]


def test_railway_service_is_single_replica_with_readiness_probe() -> None:
    config = tomllib.loads((REPO / "railway.toml").read_text(encoding="utf-8"))

    assert config["build"] == {
        "builder": "dockerfile",
        "dockerfilePath": "Dockerfile",
    }
    assert config["deploy"]["numReplicas"] == 1
    assert config["deploy"]["healthcheckPath"] == "/readyz"
    assert config["deploy"]["startCommand"] == "/app/scripts/railway-start.sh"
    assert config["deploy"]["overlapSeconds"] == 5
    assert config["deploy"]["drainingSeconds"] == 15


def test_railway_pr_requires_preview_mode_before_the_controller_runs() -> None:
    config = tomllib.loads((REPO / "railway.toml").read_text(encoding="utf-8"))
    deploy = config["environments"]["pr"]["deploy"]
    command = deploy.get("startCommand", config["deploy"]["startCommand"])
    assert command == "/usr/bin/env FURA_PR_PREVIEW=1 /app/scripts/railway-start.sh"


def test_container_installs_and_enforces_free_threaded_python() -> None:
    dockerfile = (REPO / "Dockerfile").read_text(encoding="utf-8")
    start = (REPO / "scripts" / "railway-start.sh").read_text(encoding="utf-8")

    assert "uv python install --install-dir /opt/python 3.14t" in dockerfile
    assert "UV_PYTHON_INSTALL_DIR=/opt/python" in dockerfile
    assert "USER ${FURA_RUNTIME_UID}:${FURA_RUNTIME_GID}" in dockerfile
    assert "FURA_RUNTIME_UID=65532" in dockerfile
    assert "FURA_RUNTIME_GID=65532" in dockerfile
    assert "--no-create-home --home-dir /tmp/furatena-home" in dockerfile
    assert "gosu passwd" in dockerfile
    assert 'os.path.realpath(sys.executable).startswith("/opt/python/")' in dockerfile
    assert 'chown -R "$FURA_RUNTIME_UID:$FURA_RUNTIME_GID" /app/app/.docs-cache' in dockerfile
    assert '--group "$FURA_RUNTIME_GID" /app/.context' in dockerfile
    assert "rm -f /usr/local/bin/uv" in dockerfile
    assert re.search(
        r"^FROM debian:trixie-slim@sha256:[0-9a-f]{64}$",
        dockerfile,
        re.MULTILINE,
    )
    assert "ghcr.io/astral-sh/uv:0.10.8@sha256:" in dockerfile
    assert "PYTHON_GIL=0" in dockerfile
    assert "sys._is_gil_enabled()" in dockerfile
    assert "sys._is_gil_enabled()" in start
    assert "RAILWAY_RUN_UID:-}" in start
    assert "RAILWAY_VOLUME_MOUNT_PATH:-}" in start
    assert 'chown -R -h "$RUNTIME_UID:$RUNTIME_GID" "$CONTENT_STATE_ROOT"' in start
    assert 'exec "$privilege_drop" "$RUNTIME_UID:$RUNTIME_GID"' in start
    assert "os.getuid() == expected != 0" in start
    assert "build --catalog-only --full --workers 1" in dockerfile
    # Frozen kit files are created owner-only during the root build.
    after_freeze = dockerfile.split("build --catalog-only --full --workers 1", 1)[1].split(
        "USER ", 1
    )[0]
    assert 'chgrp -R "$FURA_RUNTIME_GID" /app/app/frozen/brand-kit' in after_freeze
    assert "chmod -R g+rX /app/app/frozen/brand-kit" in after_freeze
    assert "ARG FURA_BUILD_GIT_SHA=$RAILWAY_GIT_COMMIT_SHA" in dockerfile
    assert "FURA_DISTRIBUTION=private-image" in dockerfile
    assert "FURA_SERVER_WORKERS=1" in dockerfile
    assert "ca-certificates git" in dockerfile
    assert "--preview" in start
    assert "--workers 1" in start
    assert "fura content reconcile" in start
    assert "FURA_FROZEN_DIR" in start
    assert "FURA_PLATFORM_ROOT" in start
    assert "FURA_RUNTIME_STATE_ROOT" in start
    assert "FURA_OUTPUT_ROOT" in start
    assert 'FURA_APP_ROOT="$APP_ROOT"' in start


def test_exact_digest_smoke_proves_sanitized_content_failures() -> None:
    workflow = (REPO / ".github/workflows/private-image.yml").read_text(encoding="utf-8")
    verifier = (REPO / "scripts/verify-content-diagnostics.sh").read_text(encoding="utf-8")

    smoke_job = workflow.split("  smoke:\n", 1)[1].split("\n  lifecycle:\n", 1)[0]
    assert "actions/checkout@" in smoke_job
    assert 'scripts/verify-content-diagnostics.sh "$SUBJECT"' in smoke_job
    assert "private-image-conformance-${{ github.sha }}" in smoke_job
    for required in (
        "read-only-state",
        "missing-subdirectory",
        "quota-exhaustion",
        "credential-rejection",
        "Traceback (most recent call last)",
        "failed_startup_exit_nonzero",
        "is not writable by uid=65532",
        "Mount the Railway volume at /data/furatena and set RAILWAY_RUN_UID=0",
        "--env FURA_CONTENT_STATE_ROOT=/tmp",
    ):
        assert required in verifier


def test_exact_digest_smoke_proves_unprivileged_volume_lifecycle() -> None:
    workflow = (REPO / ".github/workflows/private-image.yml").read_text(encoding="utf-8")
    verifier = (REPO / "scripts/verify-unprivileged-image.sh").read_text(encoding="utf-8")

    smoke_job = workflow.split("  smoke:\n", 1)[1].split("\n  lifecycle:\n", 1)[0]
    assert "actions/checkout@" in smoke_job
    assert "os.getuid() == 65532" in workflow
    assert 'scripts/verify-unprivileged-image.sh "$SUBJECT"' in smoke_job
    assert "private-image-conformance-${{ github.sha }}" in smoke_job
    for required in (
        "--read-only",
        "--user 0:0",
        "RAILWAY_RUN_UID=0",
        "RAILWAY_VOLUME_MOUNT_PATH=/data/furatena",
        "runtime_uid",
        "FIRST_GENERATION",
        "SECOND_GENERATION",
        "/_fura/content/rollback",
        "restart-after-rollback",
        "recovered-from-last-known-good",
    ):
        assert required in verifier


def test_pull_request_image_conformance_does_not_publish_to_ghcr() -> None:
    workflow = (REPO / ".github/workflows/private-image.yml").read_text(encoding="utf-8")
    pull_request = (
        (REPO / ".github/workflows/pages.yml")
        .read_text(encoding="utf-8")
        .split("  image:\n", 1)[1]
        .split("\n  ci-gate:\n", 1)[0]
    )
    smoke = workflow.split("  smoke:\n", 1)[1].split("\n  lifecycle:\n", 1)[0]

    assert "permissions:\n      contents: read" in pull_request
    assert "docker/login-action" not in pull_request
    assert "actions/attest" not in pull_request
    assert "push: false" in pull_request
    assert "load: true" in pull_request
    assert "Verify the pull-request runtime" in pull_request
    assert "Prove pull-request managed-content diagnostics" in pull_request
    assert "Prove pull-request unprivileged managed-content lifecycle" in pull_request
    assert 'scripts/verify-unprivileged-image.sh "$SUBJECT"' in pull_request
    assert "runtime-evidence/" in pull_request
    assert "if: github.event_name != 'pull_request'" in smoke

    for job in (pull_request, smoke):
        assert "--print-refs" in job
        assert (
            "FURA_DIAGNOSTIC_CONTENT_REF: ${{ steps.starter-candidate.outputs.diagnostic }}" in job
        )
        assert "FURA_CONFORMANCE_FIRST_REF: ${{ steps.starter-candidate.outputs.first }}" in job
        assert "FURA_CONFORMANCE_SECOND_REF: ${{ steps.starter-candidate.outputs.second }}" in job


def test_railway_uses_locked_pounce_without_keep_alive_workaround() -> None:
    start = (REPO / "scripts" / "railway-start.sh").read_text(encoding="utf-8")
    with (REPO / "uv.lock").open("rb") as lock_file:
        locked = tomllib.load(lock_file)
    pounce = next(package for package in locked["package"] if package["name"] == "bengal-pounce")

    assert version("bengal-pounce") == pounce["version"]
    assert "FURA_KEEP_ALIVE_TIMEOUT" not in start


def test_keep_alive_timeout_reaches_chirp_app_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FURA_KEEP_ALIVE_TIMEOUT", "75")
    assert _server_keep_alive_timeout() == 75.0


def test_private_image_defaults_to_one_serving_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FURA_DISTRIBUTION", "private-image")
    monkeypatch.delenv("FURA_SERVER_WORKERS", raising=False)
    assert _server_workers() == 1


def test_local_runtime_keeps_automatic_serving_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FURA_DISTRIBUTION", raising=False)
    monkeypatch.delenv("FURA_SERVER_WORKERS", raising=False)
    assert _server_workers() == 0


def test_serving_worker_override_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FURA_SERVER_WORKERS", "2")
    assert _server_workers() == 2


@pytest.mark.parametrize("value", ("0", "-1", "not-a-number"))
def test_serving_worker_override_rejects_invalid_values(
    monkeypatch: pytest.MonkeyPatch,
    value: str,
) -> None:
    monkeypatch.setenv("FURA_SERVER_WORKERS", value)
    with pytest.raises(ValueError, match="FURA_SERVER_WORKERS must be a positive integer"):
        _server_workers()


@pytest.mark.parametrize("value", ("0", "-1", "not-a-number"))
def test_keep_alive_timeout_rejects_invalid_values(
    monkeypatch: pytest.MonkeyPatch,
    value: str,
) -> None:
    monkeypatch.setenv("FURA_KEEP_ALIVE_TIMEOUT", value)
    with pytest.raises(ValueError, match="FURA_KEEP_ALIVE_TIMEOUT"):
        _server_keep_alive_timeout()


def test_railway_runbook_checks_bulk_artifact_integrity() -> None:
    runbook = (REPO / "docs" / "RAILWAY.md").read_text(encoding="utf-8")
    verifier = (REPO / "scripts" / "verify-live-artifacts.py").read_text(encoding="utf-8")

    assert 'python scripts/verify-live-artifacts.py "$ORIGIN"' in runbook
    for path in (
        "/catalog.json",
        "/catalog/query.json",
        "/search.json",
        "/semantic.json",
        "/llms-full.txt",
    ):
        assert path in verifier


def test_team_only_bootstrap_limits_ownership_to_the_private_directory() -> None:
    start = (REPO / "scripts/railway-start.sh").read_text()
    branch = start.split('if [ -n "${FURA_TEAM_DB:-}" ]', 1)[1].split("  else\n", 1)[0]
    assert '[ -z "${FURA_CONTENT_REPOSITORY:-}" ]' in branch
    assert '[ -L "$team_root" ]' in branch
    assert '"$team_root/workspaces.sqlite"' in branch
    assert 'install -d -m 0700 -o "$RUNTIME_UID" -g "$RUNTIME_GID" "$team_root"' in branch
    assert "chown -R" not in branch
    assert start.index("install -d -m 0700") < start.index('exec "$privilege_drop"')
