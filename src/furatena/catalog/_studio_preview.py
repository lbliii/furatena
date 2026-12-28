"""Studio release credentials, independent of GitHub write and delivery authority."""

from __future__ import annotations

import hmac
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlencode

from furatena.catalog.author_review import AuthorReviewConfigError, AuthorReviewTarget
from furatena.catalog.preview_auth_contracts import canonical_preview_origin


@dataclass(frozen=True)
class PreviewIssuer:
    target: AuthorReviewTarget
    origin: str
    key: bytes = field(repr=False)

    @classmethod
    def from_environment(cls, target: AuthorReviewTarget, env: Mapping[str, str]) -> PreviewIssuer:
        try:
            origin = canonical_preview_origin(env.get("FURA_STUDIO_PREVIEW_ORIGIN", ""))
        except ValueError as exc:
            raise AuthorReviewConfigError(
                "Set FURA_STUDIO_PREVIEW_ORIGIN to a dedicated HTTPS origin without a path."
            ) from exc
        secret = env.get("FURA_STUDIO_PREVIEW_SECRET", "")
        if not re.fullmatch(r"[!-~]{32,}", secret):
            raise AuthorReviewConfigError(
                "Set an independent FURA_STUDIO_PREVIEW_SECRET of at least 32 printable ASCII characters without spaces."
            )
        return cls(target, origin, secret.encode())

    def _password(self, identity: str) -> str:
        message = json.dumps(
            ["site-v1", self.origin, self.target.repository, self.target.base_ref, identity]
        )
        return identity + "." + hmac.digest(self.key, message.encode(), "sha256").hex()

    def issue(self, number: int, head: str, path: str) -> tuple[str, str]:
        identity = f"{number}.{head}"
        query = urlencode({"review": identity, "page": path})
        return f"{self.origin}/?{query}", self._password(identity)

    def verify(self, password: str) -> tuple[int, str] | None:
        match = re.fullmatch(r"([1-9][0-9]{0,18})\.([a-f0-9]{40})\.[a-f0-9]{64}", password)
        if not match or not hmac.compare_digest(
            password, self._password(password.rpartition(".")[0])
        ):
            return None
        return int(match[1]), match[2]
