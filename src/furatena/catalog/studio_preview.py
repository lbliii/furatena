"""Read-only, on-demand Studio preview host. Deploy separately from Studio and the live site."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from chirp import App

from furatena.catalog._studio_preview import PreviewIssuer
from furatena.catalog.author_github import GitHubAPI
from furatena.catalog.author_review import (
    PREVIEW_AUTH_REALM,
    AuthorReviewTarget,
    presented_preview_token,
)
from furatena.catalog.content_deployment import ContentDeploymentConfig, ContentDeploymentStore
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.preview_security import PreviewAccessCredentials, PreviewEnvironment
from furatena.catalog.runtime import ServeConfig, ServeMode


@dataclass
class _Site:
    # Keep the checkout alive until the last in-flight request finishes, even after eviction.
    workspace: tempfile.TemporaryDirectory[str]
    app: App


class StudioPreview:
    """One private repository per origin. Only immutable builds are cached, never approvals."""

    def __init__(self) -> None:
        config = ContentDeploymentConfig.from_environment()
        token = os.environ.get("FURA_CONTENT_GITHUB_TOKEN", "").strip()
        if (
            not config
            or not token
            or any(
                os.environ.get(key)
                for key in (
                    "FURA_CONTENT_REFRESH_TOKEN",
                    "FURA_STUDIO_DELIVERY_TOKEN",
                    "FURA_STUDIO_REVIEW_TOKEN",
                    "FURA_STUDIO_REVIEW_SECRET",
                    "FURA_PR_PREVIEW",
                )
            )
        ):
            raise ValueError(
                "Configure only a read-only GitHub content source on the preview host."
            )
        target = AuthorReviewTarget(
            config.repository.removeprefix("https://github.com/").removesuffix(".git"), config.ref
        )
        self.issuer = PreviewIssuer.from_environment(target, os.environ)
        if (
            token.encode() == self.issuer.key
            or os.environ.get("FURA_BASE_URL", "").rstrip("/") != self.issuer.origin
        ):
            raise ValueError(
                "Use a separate preview password secret and set FURA_BASE_URL to the preview origin."
            )
        self.config = config
        self.api = GitHubAPI(target.repository, token)
        self._sites: dict[tuple[int, str], _Site] = {}
        self._lock = threading.Lock()

    def _current(self, number: int, head: str) -> bool:
        pull = self.api.request("GET", f"/pulls/{number}")
        target = self.issuer.target
        return (
            pull["number"] == number
            and pull["state"] == "open"
            and pull["base"]["ref"] == target.base_ref
            and pull["head"]["sha"] == head
            and re.fullmatch(r"furatena/studio/[0-9a-f]{32}", pull["head"]["ref"]) is not None
            and all(
                pull[side]["repo"]["full_name"] == target.repository
                and pull[side]["repo"]["private"] is True
                for side in ("head", "base")
            )
        )

    def _build(self, number: int, head: str, password: str) -> _Site:
        self.config.state_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        workspace = tempfile.TemporaryDirectory(dir=self.config.state_root)
        root = Path(workspace.name)
        store = ContentDeploymentStore(
            replace(self.config, ref=f"refs/pull/{number}/head", state_root=root)
        )
        source = root / "source"
        if store._checkout(source) != head:
            raise ValueError("The review head changed during checkout.")
        store._validate_source(source)
        site = (source / self.config.subdirectory).resolve()
        if not site.is_relative_to(source) or not (site / "docs.yaml").is_file():
            raise ValueError("Missing site configuration.")
        frozen = root / "frozen"
        store._validate_frozen(frozen, store._freeze(site, frozen))
        identity = PreviewEnvironment(
            number,
            head,
            f"https://github.com/{self.issuer.target.repository}/pull/{number}",
            self.issuer.origin,
        )
        docs = DocsApp.from_paths(
            site / "docs.yaml",
            repo_root=source,
            autodoc=False,
            serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
            studio_review=None,
            _hosted_preview=(identity, PreviewAccessCredentials(password)),
        )
        return _Site(workspace, docs.create_app())

    def _resolve(self, number: int, head: str, password: str) -> _Site | None:
        key = (number, head)
        # Never reuse a validation that waited behind another checkout.
        with self._lock:
            cached = self._sites.get(key)
        if not self._current(number, head):
            with self._lock:
                self._sites.pop(key, None)
            return None
        if cached:
            return cached
        with self._lock:
            if key in self._sites:
                return self._sites[key] if self._current(number, head) else None
            site = self._build(number, head, password)
            if not self._current(number, head):
                return None
            if len(self._sites) >= 3:
                self._sites.pop(next(iter(self._sites)))
            self._sites[key] = site
            return site

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            while True:
                event = await receive()
                if event["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif event["type"] == "lifespan.shutdown":
                    self._sites.clear()
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return

        async def reply(status: int, text: str, location: str = "") -> None:
            headers = [
                (b"content-type", b"text/plain; charset=utf-8"),
                (b"cache-control", b"private, no-store"),
                (b"x-robots-tag", b"noindex, nofollow, noarchive, nosnippet"),
                (b"vary", b"Authorization"),
            ]
            if status == 401:
                headers.append((b"www-authenticate", PREVIEW_AUTH_REALM.encode()))
            if location:
                headers.append((b"location", location.encode()))
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": text.encode()})

        if scope["path"] in ("/healthz", "/readyz"):
            return await reply(200, "Preview host ready.")
        headers = dict(scope["headers"])
        if (
            headers.get(b"host", b"").decode("latin1").lower()
            != urlsplit(self.issuer.origin).netloc
        ):
            return await reply(421, "Use the configured preview domain.")
        password = presented_preview_token(headers.get(b"authorization", b"").decode("latin1"))
        identity = self.issuer.verify(password)
        query = parse_qs(scope.get("query_string", b"").decode("latin1"), keep_blank_values=True)
        if not identity or ("review" in query and query["review"] != [password.rpartition(".")[0]]):
            return await reply(401, "Enter the password for this review.")
        if scope["method"] not in ("GET", "HEAD"):
            return await reply(405, "Read-only preview.")
        if scope["path"].startswith(("/_fura/content/", "/docs/_author/")):
            return await reply(404, "No such preview page.")
        try:
            site = await asyncio.to_thread(self._resolve, *identity, password)
        except Exception as exc:
            # Provider and checkout messages can contain paths or private content.
            logging.getLogger(__name__).warning(
                "Cannot serve Studio review %d (%s)", identity[0], type(exc).__name__
            )
            return await reply(
                503, "Cannot verify or build this preview. Check the review and retry."
            )
        if not site:
            return await reply(404, "This preview is no longer current.")
        if scope["path"] == "/" and "review" in query:
            path = query.get("page", [""])[0]
            if not re.fullmatch(r"/(?!/)[a-zA-Z0-9._~%/-]*", path):
                return await reply(400, "Invalid start page.")
            return await reply(303, "Opening the reviewed page.", path)
        await site.app(scope, receive, send)


if __name__ == "__main__":
    import pounce

    pounce.run(
        StudioPreview(),
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8080")),
        workers=1,
    )
