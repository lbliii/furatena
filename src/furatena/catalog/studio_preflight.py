"""Read-only first-run checks from the trusted Studio checkout."""

from __future__ import annotations

import http.client
import os
import subprocess
import sys
import time
from urllib.parse import urlsplit

from furatena.catalog import _studio_delivery, _studio_publication
from furatena.catalog.author_github import GitHubReviewTransport
from furatena.catalog.author_review import author_review_from_environment


def _preview_protected(origin: str) -> bool:
    for path, expected in (
        ("/readyz", 200),
        ("/preview-manifest.json", 401),
        ("/search.json", 401),
    ):
        conn = http.client.HTTPSConnection(urlsplit(origin).netloc, timeout=10)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            if response.status != expected:
                return False
            if expected == 401 and (
                "no-store" not in response.getheader("Cache-Control", "").lower()
                or "noindex" not in response.getheader("X-Robots-Tag", "").lower()
            ):
                return False
        finally:
            conn.close()
    return True


def _checkout() -> str:
    # Do not pass Studio credentials to Git or invoke repository hooks.
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", "HEAD"],
        text=True,
        stderr=subprocess.DEVNULL,
        env={"PATH": os.defpath, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
        timeout=10,
    ).strip()


def _problem() -> str:
    step = "Check the Studio GitHub, delivery and full-site preview settings."
    try:
        service = author_review_from_environment()
        if not service or not isinstance(service.transport, GitHubReviewTransport):
            return step
        transport = service.transport
        issuer = transport.preview_issuer
        if not issuer or not transport.delivery_token:
            return step
        step = "Run in the author checkout at the configured initial commit."
        if _checkout() != transport.base:
            return step
        step = "Check private repository access and enable automatic deletion of merged branches."
        repo = transport.api.request("GET", "")
        if (
            repo["full_name"] != transport.target.repository
            or repo["private"] is not True
            or repo["archived"] is not False
            or repo["delete_branch_on_merge"] is not True
        ):
            return step
        step = "Check Administration read access, branch protection and the initial branch commit."
        if not transport._protected_at(transport.base):
            return step
        step = "Check the reader domain, readiness, active commit, rollback hold and startup refresh settings."
        origin = transport.live_origin
        state = _studio_delivery._state(origin)
        deadline = time.monotonic() + 12
        build = _studio_publication._identity(origin, deadline)
        if (
            state["lifecycle_state"] != "active"
            or state["rollback_hold"] is not False
            or state["receipt"]["resolved_ref"] != transport.base
            or state["active_generation"] != build["content"]["generation"]
            or _studio_publication._ready(origin, transport.base, build, deadline)
        ):
            return step
        step = "Check preview readiness and deny anonymous access to the manifest and search index."
        if not _preview_protected(issuer.origin):
            return step
    except Exception:
        # Never echo HTTP bodies, credentials or private configuration.
        return step
    return ""


def _main() -> int:
    if sys.argv[1:] != ["--check"]:
        print(
            "From the initial Studio checkout, use --check to query GitHub, the reader and preview host without writes.",
            file=sys.stderr,
        )
        return 2
    if problem := _problem():
        print(problem, file=sys.stderr)
        return 1
    print(
        "Initial read checks passed. Complete a reviewed staging release and restore before going live."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
