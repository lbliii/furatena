"""Review-only handoff of Studio pages. No merge or publication authority."""

from __future__ import annotations

import base64
import binascii
import html
import os
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from threading import RLock
from typing import Protocol, runtime_checkable

from furatena.catalog.author_store import source_revision

_REPOSITORY_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_BASE_REF_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
_REVISION_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_MAX_SOURCE_CHARS = 1_000_000
_TOKEN_BYTES = 32


class AuthorReviewError(Exception):
    """Expected review failure with a surface name and a recovery action."""

    def __init__(
        self,
        message: str,
        *,
        rule_id: str,
        next_action: str,
        failure: str = "rejected",
    ) -> None:
        self.rule_id = rule_id
        self.next_action = next_action
        self.failure = failure
        super().__init__(message)


class AuthorReviewConfigError(ValueError):
    """Raised when review configuration cannot be used safely."""


@dataclass(frozen=True, slots=True)
class AuthorReviewTarget:
    """The one repository a Studio review may name."""

    repository: str
    base_ref: str

    def __post_init__(self) -> None:
        repository = _repository(self.repository)
        base_ref = _base_ref(self.base_ref)
        object.__setattr__(self, "repository", repository)
        object.__setattr__(self, "base_ref", base_ref)


@dataclass(frozen=True, slots=True)
class ReviewDiagnostic:
    severity: str
    message: str
    rule_id: str
    next_action: str

    def to_dict(self) -> dict[str, str]:
        return {
            "severity": self.severity,
            "message": self.message,
            "rule_id": self.rule_id,
            "next_action": self.next_action,
        }


@dataclass(frozen=True, slots=True)
class ReviewSubmission:
    repository: str
    base_ref: str
    source_key: str
    slug: str
    source_revision: str
    source_text: str
    actor: str
    repository_path: str = ""
    public_eligible: bool = False
    files: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class ReviewRecord:
    pull_number: int
    repository: str
    base_ref: str
    source_key: str
    slug: str
    head_revision: str
    source_text: str
    state: str
    merged: bool
    review_required: bool
    opened_remotely: bool
    preview_token: str
    submitters: tuple[tuple[str, str], ...]
    approvals: tuple[tuple[str, str], ...]
    invalidated_revisions: tuple[str, ...]
    head_commit: str = ""
    merge_commit: str = ""
    review_status: str = ""


@dataclass(frozen=True, slots=True)
class ReviewReceipt:
    ok: bool
    repository: str
    base_ref: str
    pull_number: int | None
    source_revision: str
    preview_url: str
    preview_status: str
    preview_token: str
    review_required: bool
    opened_remotely: bool
    state: str
    merged: bool
    failure: str
    diagnostics: tuple[ReviewDiagnostic, ...]
    head_commit: str = ""
    merge_commit: str = ""
    review_status: str = ""
    deployment_status: str = ""
    live_url: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "repository": self.repository,
            "base_ref": self.base_ref,
            "pull_number": self.pull_number,
            "source_revision": self.source_revision,
            "preview_url": self.preview_url,
            "preview_status": self.preview_status,
            "preview_token": self.preview_token,
            "review_required": self.review_required,
            "opened_remotely": self.opened_remotely,
            "head_commit": self.head_commit,
            "merge_commit": self.merge_commit,
            "review_status": self.review_status,
            "deployment_status": self.deployment_status,
            "live_url": self.live_url,
            "state": self.state,
            "merged": self.merged,
            "failure": self.failure,
            "diagnostics": [item.to_dict() for item in self.diagnostics],
        }


@dataclass(frozen=True, slots=True)
class ReviewMergeGate:
    """Whether the current head has a review that could later allow merge.

    Satisfying the gate does not publish the catalog or merge a pull request.
    """

    allowed: bool
    publishes: bool
    pull_number: int | None
    head_revision: str
    reason: str

    def __post_init__(self) -> None:
        if self.publishes:
            raise ValueError(
                "A review-only merge gate cannot publish the catalog or merge the review."
            )


@dataclass(frozen=True, slots=True)
class PreviewRead:
    status: str
    pull_number: int | None
    requested_revision: str
    current_revision: str
    source_text: str
    files: tuple[tuple[str, str], ...] = ()

    def render(self) -> str:
        if not self.files:
            return render_submitted_body(self.source_text)
        return "".join(
            f"<section><h2>{html.escape(path)}</h2>{render_submitted_body(source)}</section>"
            for path, source in self.files
        )


class ReviewTransport(Protocol):
    """Stores review-only pull identities. Implementations must not publish."""

    def upsert(self, submission: ReviewSubmission) -> ReviewRecord: ...

    def get(self, pull_number: int) -> ReviewRecord | None: ...

    def approve(
        self, pull_number: int, source_revision: str, *, reviewer: str
    ) -> tuple[ReviewRecord, bool]: ...


@runtime_checkable
class RemoteReviewTransport(ReviewTransport, Protocol):
    """A remote provider rechecks the PR before disclosing any preview."""

    public_path: str

    def observe(self, submission: ReviewSubmission) -> ReviewRecord: ...

    def read_preview(self, number: int, revision: str, token: str) -> PreviewRead: ...


class MemoryReviewTransport:
    """In-process review store for tests and local Studio sessions.

    Pull numbers are local. Nothing is sent to GitHub or Railway.
    """

    def __init__(self) -> None:
        self._lock = RLock()
        self._next_number = 1
        self._open: dict[tuple[str, str, str], ReviewRecord] = {}
        self._by_number: dict[int, ReviewRecord] = {}

    def upsert(self, submission: ReviewSubmission) -> ReviewRecord:
        key = (submission.repository, submission.base_ref, submission.source_key)
        with self._lock:
            current = self._open.get(key)
            if current is not None and current.state == "open":
                if current.head_revision == submission.source_revision:
                    return current
                invalidated = tuple(
                    dict.fromkeys((*current.invalidated_revisions, current.head_revision))
                )
                updated = ReviewRecord(
                    pull_number=current.pull_number,
                    repository=current.repository,
                    base_ref=current.base_ref,
                    source_key=current.source_key,
                    slug=submission.slug,
                    head_revision=submission.source_revision,
                    source_text=submission.source_text,
                    state="open",
                    merged=False,
                    review_required=True,
                    opened_remotely=False,
                    preview_token=secrets.token_urlsafe(_TOKEN_BYTES),
                    submitters=(
                        *current.submitters,
                        (submission.source_revision, submission.actor),
                    ),
                    # A reverted digest starts a new review round. It must not
                    # resurrect either the old token or a prior approval.
                    approvals=tuple(
                        pair for pair in current.approvals if pair[0] != submission.source_revision
                    ),
                    invalidated_revisions=tuple(
                        rev for rev in invalidated if rev != submission.source_revision
                    ),
                )
                self._open[key] = updated
                self._by_number[updated.pull_number] = updated
                return updated
            number = self._next_number
            self._next_number += 1
            created = ReviewRecord(
                pull_number=number,
                repository=submission.repository,
                base_ref=submission.base_ref,
                source_key=submission.source_key,
                slug=submission.slug,
                head_revision=submission.source_revision,
                source_text=submission.source_text,
                state="open",
                merged=False,
                review_required=True,
                opened_remotely=False,
                preview_token=secrets.token_urlsafe(_TOKEN_BYTES),
                submitters=((submission.source_revision, submission.actor),),
                approvals=(),
                invalidated_revisions=(),
            )
            self._open[key] = created
            self._by_number[number] = created
            return created

    def get(self, pull_number: int) -> ReviewRecord | None:
        with self._lock:
            return self._by_number.get(pull_number)

    def approve(
        self, pull_number: int, source_revision: str, *, reviewer: str
    ) -> tuple[ReviewRecord, bool]:
        with self._lock:
            current = self._by_number.get(pull_number)
            if current is None:
                raise AuthorReviewError(
                    f"Review {pull_number} does not exist in the local review store.",
                    rule_id="fura.studio_review.rejected",
                    next_action="Submit the saved page before recording a review.",
                )
            submitter = dict(current.submitters).get(source_revision)
            if submitter is None:
                raise AuthorReviewError(
                    "That revision was never submitted on this review.",
                    rule_id="fura.studio_review.rejected",
                    next_action="Approve the revision shown on the current preview.",
                )
            if reviewer == submitter:
                return current, False
            if (source_revision, reviewer) in current.approvals:
                return current, True
            updated = ReviewRecord(
                pull_number=current.pull_number,
                repository=current.repository,
                base_ref=current.base_ref,
                source_key=current.source_key,
                slug=current.slug,
                head_revision=current.head_revision,
                source_text=current.source_text,
                state=current.state,
                merged=False,
                review_required=True,
                opened_remotely=False,
                preview_token=current.preview_token,
                submitters=current.submitters,
                approvals=(*current.approvals, (source_revision, reviewer)),
                invalidated_revisions=current.invalidated_revisions,
            )
            self._by_number[pull_number] = updated
            open_key = (updated.repository, updated.base_ref, updated.source_key)
            open_record = self._open.get(open_key)
            if open_record is not None and open_record.pull_number == pull_number:
                self._open[open_key] = updated
            return updated, True

    def close(self, pull_number: int) -> ReviewRecord:
        """Close a local review so a later submission allocates a new number."""

        with self._lock:
            current = self._by_number.get(pull_number)
            if current is None:
                raise AuthorReviewError(
                    f"Review {pull_number} does not exist in the local review store.",
                    rule_id="fura.studio_review.rejected",
                    next_action="Submit the saved page before closing a review.",
                )
            closed = ReviewRecord(
                pull_number=current.pull_number,
                repository=current.repository,
                base_ref=current.base_ref,
                source_key=current.source_key,
                slug=current.slug,
                head_revision=current.head_revision,
                source_text="",
                state="closed",
                merged=False,
                review_required=True,
                opened_remotely=False,
                preview_token="",
                submitters=current.submitters,
                approvals=current.approvals,
                invalidated_revisions=tuple(
                    dict.fromkeys((*current.invalidated_revisions, current.head_revision))
                ),
            )
            self._by_number[pull_number] = closed
            open_key = (closed.repository, closed.base_ref, closed.source_key)
            open_record = self._open.get(open_key)
            if open_record is not None and open_record.pull_number == pull_number:
                del self._open[open_key]
            return closed


class AuthorReviewService:
    """Accept saved page edits and bind a protected preview to the current head."""

    def __init__(
        self,
        target: AuthorReviewTarget,
        transport: ReviewTransport | None = None,
    ) -> None:
        self.target = target
        self.transport = transport if transport is not None else MemoryReviewTransport()

    @property
    def supports_status(self) -> bool:
        return isinstance(self.transport, RemoteReviewTransport)

    @property
    def public_path(self) -> str:
        return (
            self.transport.public_path if isinstance(self.transport, RemoteReviewTransport) else ""
        )

    def submit(self, submission: ReviewSubmission, *, status_only: bool = False) -> ReviewReceipt:
        try:
            self._validate_submission(submission)
            if status_only:
                if not isinstance(self.transport, RemoteReviewTransport):
                    raise AuthorReviewError(
                        "No remote review is configured for this Studio session.",
                        rule_id="fura.studio_review.rejected",
                        next_action="Use the local review receipt.",
                    )
                record = self.transport.observe(submission)
            else:
                record = self.transport.upsert(submission)
        except AuthorReviewError as error:
            return _failed_receipt(
                submission,
                message=str(error),
                rule_id=error.rule_id,
                next_action=error.next_action,
                failure=error.failure,
            )
        return _receipt(record, preview_status="current" if record.state == "open" else "absent")

    def read_preview(self, pull_number: int, revision_hex: str, *, token: str) -> PreviewRead:
        if pull_number < 1:
            return PreviewRead("absent", None, "", "", "")
        requested = f"sha256:{revision_hex}"
        if not _REVISION_RE.fullmatch(requested):
            return PreviewRead("absent", pull_number, requested, "", "")
        if isinstance(self.transport, RemoteReviewTransport):
            return self.transport.read_preview(pull_number, requested, token)
        record = self.transport.get(pull_number)
        if record is None or record.state != "open":
            return PreviewRead("absent", pull_number, requested, "", "")
        if requested != record.head_revision or requested in record.invalidated_revisions:
            return PreviewRead("invalid", pull_number, requested, record.head_revision, "")
        if not _token_matches(token, record.preview_token):
            return PreviewRead("unauthorized", pull_number, requested, record.head_revision, "")
        return PreviewRead(
            "current",
            pull_number,
            requested,
            record.head_revision,
            record.source_text,
        )

    def record_review(
        self, pull_number: int, source_revision: str, *, reviewer: str
    ) -> ReviewMergeGate:
        reviewer_name = reviewer.strip()
        if not reviewer_name:
            raise AuthorReviewError(
                "A reviewer identity is required before this approval can be recorded.",
                rule_id="fura.studio_review.rejected",
                next_action="Record the review as a person other than the writer.",
            )
        if not _REVISION_RE.fullmatch(source_revision):
            raise AuthorReviewError(
                "Review the exact source revision that was submitted for this page.",
                rule_id="fura.studio_review.rejected",
                next_action="Use the revision shown on the current preview.",
            )
        _record, accepted = self.transport.approve(
            pull_number, source_revision, reviewer=reviewer_name
        )
        gate = self.merge_gate(pull_number)
        if accepted or gate.allowed:
            return gate
        return ReviewMergeGate(
            allowed=False,
            publishes=False,
            pull_number=gate.pull_number,
            head_revision=gate.head_revision,
            reason=(
                "The writer cannot approve their own revision. "
                "Ask a different reviewer before merge."
            ),
        )

    def merge_gate(self, pull_number: int) -> ReviewMergeGate:
        record = self.transport.get(pull_number)
        if record is None or record.state != "open":
            return ReviewMergeGate(
                allowed=False,
                publishes=False,
                pull_number=pull_number if record is None else record.pull_number,
                head_revision="" if record is None else record.head_revision,
                reason="An open review is required before merge. Submit the saved page again.",
            )
        submitter = dict(record.submitters).get(record.head_revision, "")
        current_approval = any(
            revision == record.head_revision and reviewer != submitter
            for revision, reviewer in record.approvals
        )
        if current_approval:
            return ReviewMergeGate(
                allowed=True,
                publishes=False,
                pull_number=record.pull_number,
                head_revision=record.head_revision,
                reason=(
                    "A different reviewer approved the current revision. "
                    "This review does not publish or merge."
                ),
            )
        stale = any(revision != record.head_revision for revision, _reviewer in record.approvals)
        if stale:
            reason = (
                "An approval of a previous revision cannot publish or merge the current edit. "
                "Review the revision the preview is serving."
            )
        else:
            reason = (
                "GitHub review is required before merge. "
                "The submission stays open and does not publish."
            )
        return ReviewMergeGate(
            allowed=False,
            publishes=False,
            pull_number=record.pull_number,
            head_revision=record.head_revision,
            reason=reason,
        )

    def close(self, pull_number: int) -> None:
        transport = self.transport
        closer = getattr(transport, "close", None)
        if closer is None:
            raise AuthorReviewError(
                "This review transport cannot close a local review.",
                rule_id="fura.studio_review.rejected",
                next_action="Use the local review transport for the pilot.",
            )
        closer(pull_number)

    def _validate_submission(self, submission: ReviewSubmission) -> None:
        repository = _repository(submission.repository)
        base_ref = _base_ref(submission.base_ref)
        if repository != self.target.repository or base_ref != self.target.base_ref:
            raise AuthorReviewError(
                (
                    "Studio review is limited to "
                    f"{self.target.repository} on {self.target.base_ref}."
                ),
                rule_id="fura.studio_review.rejected",
                next_action="Submit the page to the one configured repository and base branch.",
            )
        if not submission.actor.strip():
            raise AuthorReviewError(
                "The signed-in writer is required before submitting for review.",
                rule_id="fura.studio_review.rejected",
                next_action="Open Studio as a contributor and submit the saved page again.",
            )
        if not submission.slug.strip() or not submission.source_key.strip():
            raise AuthorReviewError(
                "A saved page is required before submitting for review.",
                rule_id="fura.studio_review.rejected",
                next_action="Save the page in Studio, then submit that revision.",
            )
        if ".." in submission.source_key.split("/"):
            raise AuthorReviewError(
                "The page path cannot leave its mount.",
                rule_id="fura.studio_review.rejected",
                next_action="Submit a page that belongs to the open catalog.",
            )
        if not _REVISION_RE.fullmatch(submission.source_revision):
            raise AuthorReviewError(
                "Submit the saved source revision.",
                rule_id="fura.studio_review.rejected",
                next_action="Reload Studio and submit the revision shown after saving.",
            )
        if len(submission.source_text) > _MAX_SOURCE_CHARS:
            raise AuthorReviewError(
                "The saved page is too large to submit for review.",
                rule_id="fura.studio_review.rejected",
                next_action="Shorten the page and save it before submitting again.",
            )
        if source_revision(submission.source_text) != submission.source_revision:
            raise AuthorReviewError(
                "The saved page changed before review submission.",
                rule_id="fura.studio_review.rejected",
                next_action="Save the page again, then submit that revision.",
                failure="conflict",
            )


def author_review_from_environment(
    environ: Mapping[str, str] | None = None,
) -> AuthorReviewService | None:
    """Only the explicitly selected GitHub transport can use credentials."""

    env = (
        environ
        if environ is not None
        else {
            "FURA_STUDIO_REVIEW_REPOSITORY": os.environ.get("FURA_STUDIO_REVIEW_REPOSITORY", ""),
            "FURA_STUDIO_REVIEW_BASE": os.environ.get("FURA_STUDIO_REVIEW_BASE", ""),
            "FURA_STUDIO_REVIEW_TRANSPORT": os.environ.get("FURA_STUDIO_REVIEW_TRANSPORT", ""),
            "FURA_STUDIO_REVIEW_CHANGELOG": os.environ.get("FURA_STUDIO_REVIEW_CHANGELOG", ""),
            "FURA_STUDIO_REVIEW_TOKEN": os.environ.get("FURA_STUDIO_REVIEW_TOKEN", ""),
            "FURA_STUDIO_REVIEW_SECRET": os.environ.get("FURA_STUDIO_REVIEW_SECRET", ""),
            "FURA_STUDIO_REVIEW_LIVE_ORIGIN": os.environ.get("FURA_STUDIO_REVIEW_LIVE_ORIGIN", ""),
            "FURA_STUDIO_REVIEW_PUBLIC_PATH": os.environ.get("FURA_STUDIO_REVIEW_PUBLIC_PATH", ""),
            "FURA_STUDIO_REVIEW_PREFIX": os.environ.get("FURA_STUDIO_REVIEW_PREFIX", ""),
            "FURA_STUDIO_PREVIEW_ORIGIN": os.environ.get("FURA_STUDIO_PREVIEW_ORIGIN", ""),
            "FURA_STUDIO_PREVIEW_SECRET": os.environ.get("FURA_STUDIO_PREVIEW_SECRET", ""),
            "FURA_STUDIO_DELIVERY_TOKEN": os.environ.get("FURA_STUDIO_DELIVERY_TOKEN", ""),
            "FURA_STUDIO_REVIEWER_IDS": os.environ.get("FURA_STUDIO_REVIEWER_IDS", ""),
            "FURA_STUDIO_REVIEW_BASE_SHA": os.environ.get("FURA_STUDIO_REVIEW_BASE_SHA", ""),
        }
    )
    repository = env.get("FURA_STUDIO_REVIEW_REPOSITORY", "").strip()
    base_ref = env.get("FURA_STUDIO_REVIEW_BASE", "").strip()
    transport_name = env.get("FURA_STUDIO_REVIEW_TRANSPORT", "").strip().lower()
    if transport_name not in {"", "memory", "github"}:
        raise AuthorReviewConfigError(
            "Set FURA_STUDIO_REVIEW_TRANSPORT to memory or github for Studio review."
        )
    if transport_name != "github":
        if (
            env.get("FURA_STUDIO_REVIEW_TOKEN", "").strip()
            or env.get("FURA_STUDIO_REVIEW_SECRET", "").strip()
            or env.get("FURA_STUDIO_DELIVERY_TOKEN", "").strip()
            or env.get("FURA_STUDIO_PREVIEW_SECRET", "").strip()
            or env.get("FURA_STUDIO_PREVIEW_ORIGIN", "").strip()
        ):
            raise AuthorReviewConfigError(
                "Unset FURA_STUDIO_REVIEW_TOKEN and FURA_STUDIO_REVIEW_SECRET and remove hosted preview and delivery settings before using local Studio review."
            )
        if not repository and not base_ref:
            return None
    if not repository or not base_ref:
        raise AuthorReviewConfigError(
            "Set both FURA_STUDIO_REVIEW_REPOSITORY (owner/name) and "
            "FURA_STUDIO_REVIEW_BASE before submitting a page for review."
        )
    try:
        target = AuthorReviewTarget(repository, base_ref)
    except ValueError as error:
        raise AuthorReviewConfigError(str(error)) from error
    if transport_name == "github":
        from furatena.catalog.author_github import GitHubReviewTransport

        return AuthorReviewService(target, GitHubReviewTransport(target, env))
    return AuthorReviewService(target, MemoryReviewTransport())


def resolve_studio_wikilinks(body: str, urls: dict[str, str], content_format: str) -> str:
    """Use the standard resolver on one in-memory buffer without reading other files."""
    from pathlib import Path

    from furatena.catalog.sources import FilesystemScanner, MountSourceConfig, PageSource

    scanner = FilesystemScanner(MountSourceConfig())
    page = PageSource(Path("preview.md"), content_format, {}, body, "preview.md", "/", "")
    return scanner.resolve_wikilinks([page], urls)[0].body


def render_submitted_body(source: str) -> str:
    """Render the saved markdown body the reviewer is checking."""

    from furatena.catalog.patitas_bridge import split_frontmatter
    from furatena.catalog.render import DocsRenderer

    try:
        _meta, body = split_frontmatter(source)
        if "[[" in body:
            body = resolve_studio_wikilinks(body, {}, "patitas-markdown")
        renderer = DocsRenderer()
        document, _content_ir = renderer.parse(body)
        return str(renderer.render_document(document, source=body))
    except AuthorReviewError:
        raise
    except Exception as error:
        raise AuthorReviewError(
            "The submitted page could not be rendered for preview.",
            rule_id="fura.studio_review.preview",
            next_action="Correct the saved source and submit that revision again.",
        ) from error


def presented_preview_token(authorization: str | None) -> str:
    """Read a shared preview token from Bearer or Basic username ``preview``.

    This matches the supported pull-request preview credential schemes and
    does not accept the token in a query string.
    """

    if not authorization:
        return ""
    if authorization.startswith("Bearer "):
        return authorization.removeprefix("Bearer ").strip()
    if not authorization.startswith("Basic "):
        return ""
    encoded = authorization.removeprefix("Basic ").strip()
    try:
        decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
    except binascii.Error, UnicodeDecodeError:
        return ""
    username, separator, password = decoded.partition(":")
    if not separator or username != "preview":
        return ""
    return password


_PREVIEW_ROBOTS = "noindex, nofollow, noarchive, nosnippet"
PREVIEW_AUTH_REALM = 'Basic realm="Furatena pull-request preview", charset="UTF-8"'


def preview_url(pull_number: int, source_revision: str) -> str:
    return f"/docs/_review/{pull_number}/{source_revision.removeprefix('sha256:')}"


def current_preview_document(*, pull_number: int, revision: str, body_html: str) -> str:
    safe_revision = html.escape(revision, quote=True)
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="robots" content="{_PREVIEW_ROBOTS}">'
        f"<title>Review preview {safe_revision}</title></head><body>"
        f'<p data-preview-status="current" data-preview-pull="{pull_number}" '
        f'data-preview-revision="{safe_revision}">Reviewing revision {safe_revision}.</p>'
        f"<article>{body_html}</article></body></html>"
    )


def stale_preview_document(*, pull_number: int, requested: str, current: str) -> str:
    safe_requested = html.escape(requested, quote=True)
    safe_current = html.escape(current, quote=True)
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="robots" content="{_PREVIEW_ROBOTS}">'
        "<title>Preview revision is no longer current</title></head><body>"
        f'<p data-preview-status="invalid" data-preview-pull="{pull_number}" '
        f'data-preview-revision="{safe_requested}" '
        f'data-current-revision="{safe_current}">'
        "This preview revision is no longer current. "
        f"Open revision {safe_current}.</p></body></html>"
    )


def _receipt(record: ReviewRecord, *, preview_status: str) -> ReviewReceipt:
    return ReviewReceipt(
        ok=True,
        repository=record.repository,
        base_ref=record.base_ref,
        pull_number=record.pull_number,
        source_revision=record.head_revision,
        preview_url=preview_url(record.pull_number, record.head_revision)
        if record.state == "open"
        else "",
        preview_status=preview_status,
        preview_token=record.preview_token,
        review_required=True,
        opened_remotely=record.opened_remotely,
        head_commit=record.head_commit,
        state=record.state,
        merge_commit=record.merge_commit,
        review_status=record.review_status,
        merged=record.merged,
        failure="",
        diagnostics=(),
    )


def unconfigured_review_receipt(source_revision: str = "") -> ReviewReceipt:
    """Receipt when Studio has no review repository configured."""

    return ReviewReceipt(
        ok=False,
        repository="",
        base_ref="",
        pull_number=None,
        source_revision=source_revision,
        preview_url="",
        preview_status="absent",
        preview_token="",
        review_required=True,
        opened_remotely=False,
        state="open",
        merged=False,
        failure="rejected",
        diagnostics=(
            ReviewDiagnostic(
                severity="error",
                message="Configure one GitHub repository before submitting this page for review.",
                rule_id="fura.studio_review.rejected",
                next_action=(
                    "Set FURA_STUDIO_REVIEW_REPOSITORY to owner/name and "
                    "FURA_STUDIO_REVIEW_BASE to the base branch, then submit the saved page again."
                ),
            ),
        ),
    )


def _failed_receipt(
    submission: ReviewSubmission,
    *,
    message: str,
    rule_id: str,
    next_action: str,
    failure: str,
) -> ReviewReceipt:
    return ReviewReceipt(
        ok=False,
        repository=submission.repository,
        base_ref=submission.base_ref,
        pull_number=None,
        source_revision=submission.source_revision,
        preview_url="",
        preview_status="absent",
        preview_token="",
        review_required=True,
        opened_remotely=False,
        state="open",
        merged=False,
        failure=failure,
        diagnostics=(
            ReviewDiagnostic(
                severity="error",
                message=message,
                rule_id=rule_id,
                next_action=next_action,
            ),
        ),
    )


def _repository(value: str) -> str:
    repository = value.strip()
    if _REPOSITORY_RE.fullmatch(repository) is None:
        raise ValueError(
            "Name one GitHub repository as owner/name before submitting a page for review."
        )
    return repository


def _base_ref(value: str) -> str:
    base_ref = value.strip()
    if (
        not base_ref
        or base_ref.startswith("/")
        or "//" in base_ref
        or _BASE_REF_RE.fullmatch(base_ref) is None
    ):
        raise ValueError("Name the base branch for the one configured repository.")
    return base_ref


def _token_matches(provided: str, expected: str) -> bool:
    if not provided or not expected:
        return False
    return provided.isascii() and secrets.compare_digest(provided, expected)
