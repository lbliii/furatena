#!/usr/bin/env python3
"""Verify a preview and idempotently publish one GitHub check and PR comment."""

from __future__ import annotations

import argparse
import json
import os
import urllib.parse
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from furatena.catalog.preview_conformance import (
    PreviewConformanceResult,
    inspect_preview,
    preview_comment_markdown,
)

MISSING_ENVIRONMENT = "Railway did not create an environment for PR #"
CHECK_NAME = "Furatena preview conformance"
COMMENT_MARKER = "<!-- furatena-preview -->"


def main() -> int:
    args = _parser().parse_args()
    token = os.environ.get(args.preview_token_env, "")
    github_token = os.environ.get(args.github_token_env, "")
    payload = report_preview_state(
        state=args.state,
        origin=args.origin,
        expected_sha=args.expected_sha,
        remediation=args.remediation,
        preview_token=token,
        publish=args.publish,
        repository=args.repository,
        pr_number=args.pr_number,
        github_token=github_token,
        details_url=args.details_url,
    )
    if args.output:
        Path(args.output).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "comment"}, indent=2))
    return 0


def report_preview_state(
    *,
    state: str,
    origin: str,
    expected_sha: str,
    remediation: str | None,
    preview_token: str,
    publish: bool,
    repository: str,
    pr_number: int,
    github_token: str,
    details_url: str,
) -> dict[str, object]:
    """Verify and optionally publish one preview lifecycle observation."""

    result: PreviewConformanceResult | None = None
    if state == "ready":
        if not origin or not preview_token:
            state = "failed"
            remediation = "Configure the preview origin and reviewer token, then retry conformance."
        else:
            result = inspect_preview(origin, preview_token, expected_sha)
            state = "ready" if result.ok else "failed"
            remediation = None
    comment = preview_comment_markdown(
        state,
        expected_sha,
        result=result,
        remediation=remediation,
    )
    payload = {
        "state": state,
        "ok": result.ok if result is not None else state not in {"failed"},
        "comment": comment,
        "conformance": result.to_dict() if result is not None else None,
    }
    if publish:
        if not github_token:
            raise ValueError(
                "A GitHub authentication token is required when publishing preview state."
            )
        _publish(
            repository=repository,
            pr_number=pr_number,
            head_sha=expected_sha,
            state=state,
            comment=comment,
            token=github_token,
            details_url=details_url or origin,
            summary=_check_summary(state, result, remediation),
        )
    return payload


def _publish(
    *,
    repository: str,
    pr_number: int,
    head_sha: str,
    state: str,
    comment: str,
    token: str,
    details_url: str,
    summary: str,
) -> None:
    api = _GitHubAPI(repository, token)
    external_id = f"furatena-preview:{repository}:{pr_number}:{head_sha}"
    checks = api.get(
        f"/commits/{head_sha}/check-runs?check_name={urllib.parse.quote(CHECK_NAME)}"
    ).get("check_runs", [])
    existing = next(
        (item for item in checks if item.get("external_id") == external_id),
        None,
    )
    check_payload = _check_payload(state, head_sha, external_id, details_url, summary)
    if existing is None:
        api.post("/check-runs", check_payload)
    else:
        api.patch(f"/check-runs/{existing['id']}", check_payload)

    comments = api.get(f"/issues/{pr_number}/comments?per_page=100")
    existing_comment = next(
        (item for item in comments if COMMENT_MARKER in str(item.get("body") or "")),
        None,
    )
    if existing_comment is None:
        api.post(f"/issues/{pr_number}/comments", {"body": comment})
    else:
        api.patch(f"/issues/comments/{existing_comment['id']}", {"body": comment})


def _check_payload(
    state: str,
    head_sha: str,
    external_id: str,
    details_url: str,
    summary: str,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": CHECK_NAME,
        "head_sha": head_sha,
        "external_id": external_id,
        "output": {"title": f"Furatena preview: {state}", "summary": summary},
    }
    if details_url:
        payload["details_url"] = details_url
    if state == "queued":
        payload["status"] = "queued"
    elif state in {"building", "requested"}:
        payload["status"] = "in_progress"
    else:
        payload["status"] = "completed"
        payload["conclusion"] = {
            "ready": "success",
            "failed": "failure",
            "removed": "neutral",
            "skipped": "neutral",
        }.get(state, "neutral")
    return payload


def _check_summary(
    state: str, result: PreviewConformanceResult | None, remediation: str | None = None
) -> str:
    if result is None:
        if state == "failed" and remediation and remediation.startswith(MISSING_ENVIRONMENT):
            # Keep provider diagnostics and credentials out of the check output.
            return (
                "Railway did not provision the PR environment. Application checks never ran. "
                "Verify repository access in GitHub Apps and the PR environment settings in Railway. "
                "See the PR comment for recovery steps."
            )
        return {
            "queued": "Preview request accepted for the current PR head.",
            "building": "Preview is building for the current PR head.",
            "removed": "Preview environment and review URLs were removed.",
            "skipped": (
                "Railway did not create a pull-request environment. "
                "This check does not block the pull request."
            ),
            "failed": "Preview failed. See the idempotent PR comment for remediation.",
        }.get(state, f"Preview lifecycle state: {state}.")
    passed = sum(check.ok for check in result.checks)
    return f"{passed}/{len(result.checks)} human-and-agent conformance checks passed."


class _GitHubAPI:
    def __init__(self, repository: str, token: str) -> None:
        self.base = f"https://api.github.com/repos/{repository}"
        self.token = token

    def get(self, path: str) -> Any:
        return self._request("GET", path, None)

    def post(self, path: str, payload: Mapping[str, object]) -> Any:
        return self._request("POST", path, payload)

    def patch(self, path: str, payload: Mapping[str, object]) -> Any:
        return self._request("PATCH", path, payload)

    def _request(self, method: str, path: str, payload: Mapping[str, object] | None) -> Any:
        body = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(
            self.base + path,
            data=body,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "User-Agent": "furatena-preview-report/1",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--state",
        choices=("queued", "building", "ready", "failed", "removed", "skipped"),
        required=True,
    )
    parser.add_argument("--origin", default="")
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--remediation", default=None)
    parser.add_argument("--preview-token-env", default="FURA_PREVIEW_AUTH_TOKEN")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--pr-number", type=int, default=0)
    parser.add_argument("--github-token-env", default="GITHUB_TOKEN")
    parser.add_argument("--details-url", default="")
    parser.add_argument("--output", default="")
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
