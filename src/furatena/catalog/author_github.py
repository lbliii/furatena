"""Opt-in Studio review adapter. Only validated Markdown changes can leave the checkout.

GitHub is the durable source of PR identity. An authenticated commit message binds the original
base, file, tree and parent, allowing safe retries without retaining drafts or
credentials in a second store. A review does not grant publication authority.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import json
import re
import time
from collections.abc import Mapping
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote, urlencode

from furatena.catalog.author_review import (
    AuthorReviewConfigError,
    AuthorReviewError,
    AuthorReviewTarget,
    PreviewRead,
    ReviewRecord,
    ReviewSubmission,
)
from furatena.catalog.author_store import source_revision

_SHA = re.compile("[0-9a-f]{40}")
_LIMIT = 2_000_000


def _error(message: str, *, conflict: bool = False) -> AuthorReviewError:
    return AuthorReviewError(
        message,
        rule_id="fura.studio_review.conflict" if conflict else "fura.studio_review.provider",
        next_action=(
            "Check the base and review branch with the repository owner before retrying."
            if conflict
            else "Check GitHub access and the existing pull request, then retry the saved revision."
        ),
        failure="conflict" if conflict else "provider",
    )


def _require(ok: bool) -> None:
    if not ok:
        raise _error("GitHub review no longer matches this page or revision.", conflict=True)


def _sha(value: str) -> str:
    _require(bool(_SHA.fullmatch(value)))
    return value


def _safe(path: str) -> bool:
    return all(
        re.fullmatch(r"[\w-][\w. -]*", part) and not part.endswith((".", " "))
        for part in path.split("/")
    )


class GitHubAPI:
    """Fixed origin, no redirects, no response bodies in diagnostics or automatic retries."""

    def __init__(self, repository: str, token: str):
        self._path = "/repos/" + repository
        self._token = token

    def request(self, method: str, path: str, data: dict[str, Any] | None = None) -> Any:
        connection = http.client.HTTPSConnection("api.github.com", timeout=10)
        try:
            connection.request(
                method,
                self._path + path,
                json.dumps(data).encode() if data is not None else None,
                {
                    "Authorization": "Bearer " + self._token,
                    "User-Agent": "Furatena-Studio",
                    "Accept": "application/vnd.github+json",
                    "Content-Type": "application/json",
                },
            )
            response = connection.getresponse()
            if response.status == 404 and method == "GET" and path.startswith("/git/ref/"):
                return None
            if response.status not in (200, 201):
                raise _error(
                    f"GitHub returned HTTP {response.status}. The review could not be confirmed.",
                    conflict=response.status in (409, 422),
                )
            raw = response.read(_LIMIT + 1)
            if len(raw) > _LIMIT:
                raise _error("The GitHub response exceeded the configured review size limit.")
            return json.loads(raw)
        except OSError, http.client.HTTPException, ValueError:
            raise _error(
                "GitHub did not confirm the review. Your saved page is still available."
            ) from None
        finally:
            connection.close()


def _review_status(
    reviews: object,
    head: str,
    author: object,
    *,
    merged_at: datetime | None = None,
    reviewers: frozenset[int] = frozenset(),
) -> str:
    """Summarize submitted feedback only. GitHub enforces the actual merge rules."""
    # The endpoint returns oldest first. A full page can omit newer decisions.
    if not isinstance(reviews, list) or len(reviews) >= 100 or type(author) is not int:
        return "unavailable"
    decisions: dict[int, str] = {}
    older = False
    for review in reviews:
        if not isinstance(review, dict):
            return "unavailable"
        state = review.get("state")
        if state in ("COMMENTED", "PENDING"):
            continue
        user = review.get("user")
        reviewer = user.get("id") if isinstance(user, dict) else None
        commit = review.get("commit_id")
        if (
            not isinstance(state, str)
            or state not in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")
            or not isinstance(user, dict)
            or type(reviewer) is not int
            or user.get("type") not in ("User", "Bot")
            or not isinstance(commit, str)
            or not _SHA.fullmatch(commit)
        ):
            return "unavailable"
        if user.get("type") != "User" or reviewer == author:
            continue
        if merged_at is not None and commit == head and state != "DISMISSED":
            submitted = review.get("submitted_at")
            if not isinstance(submitted, str):
                return "unavailable"
            try:
                when = datetime.fromisoformat(submitted)
            except ValueError:
                return "unavailable"
            if when.tzinfo is None or when > merged_at:
                return "unavailable"
        if state == "DISMISSED":
            if commit == head:
                decisions.pop(reviewer, None)
        elif commit == head:
            decisions[reviewer] = state
        else:
            older = True
    if "CHANGES_REQUESTED" in decisions.values():
        return "changes_requested"
    if decisions and (not reviewers or reviewers.intersection(decisions)):
        return "approval_recorded"
    return "outdated" if older else "waiting"


def release_manifest(files: tuple[tuple[str, str], ...]) -> tuple[str, str]:
    """Stable branch per path set, new review revision for any byte change."""
    paths = json.dumps([path for path, _ in files])
    manifest = json.dumps([(path, source_revision(source)) for path, source in files])
    return paths, manifest


class GitHubReviewTransport:
    """One repository, one pinned checkout and a managed branch per page or release."""

    def __init__(self, target: AuthorReviewTarget, env: Mapping[str, str]):
        self.target = target
        self.base = env.get("FURA_STUDIO_REVIEW_BASE_SHA", "")
        self.prefix = env.get("FURA_STUDIO_REVIEW_PREFIX", "")
        policy = env.get("FURA_STUDIO_REVIEW_CHANGELOG", "")
        if policy not in ("", "towncrier"):
            raise AuthorReviewConfigError(
                "Set FURA_STUDIO_REVIEW_CHANGELOG to towncrier or leave it unset for page-only submissions."
            )
        self.towncrier = bool(policy)
        self.live_origin = ""
        if origin := env.get("FURA_STUDIO_REVIEW_LIVE_ORIGIN", ""):
            from furatena.catalog.preview_auth_contracts import canonical_preview_origin

            try:
                self.live_origin = canonical_preview_origin(origin)
            except ValueError as error:
                raise AuthorReviewConfigError(
                    "Set FURA_STUDIO_REVIEW_LIVE_ORIGIN to one HTTPS origin without credentials or a path."
                ) from error
        self.public_path = env.get("FURA_STUDIO_REVIEW_PUBLIC_PATH", "")
        self._key = env.get("FURA_STUDIO_REVIEW_SECRET", "").strip().encode()
        token = env.get("FURA_STUDIO_REVIEW_TOKEN", "").strip()
        if not (
            token
            and token.isascii()
            and token.isprintable()
            and len(self._key) >= 32
            and self._key != token.encode()
            and _SHA.fullmatch(self.base)
            and _safe(self.prefix)
            and (
                not self.public_path
                or (
                    _safe(self.public_path)
                    and self.public_path.startswith(self.prefix + "/")
                    and self.public_path.endswith(".md")
                )
            )
            and _safe(target.base_ref)
            and not target.base_ref.startswith("furatena/studio/")
            and all(part not in (".", "..") for part in target.repository.split("/"))
        ):
            raise AuthorReviewConfigError(
                "GitHub requires FURA_STUDIO_REVIEW_TOKEN, a separate FURA_STUDIO_REVIEW_SECRET "
                "(at least 32 bytes), FURA_STUDIO_REVIEW_PREFIX and FURA_STUDIO_REVIEW_BASE_SHA. "
                "Use memory without credentials for local review."
            )
        self.delivery_token = env.get("FURA_STUDIO_DELIVERY_TOKEN", "").strip()
        reviewers = env.get("FURA_STUDIO_REVIEWER_IDS", "").strip()
        self.reviewers: frozenset[int] = frozenset()
        if self.delivery_token:
            if (
                not self.live_origin
                or self.public_path
                or not re.fullmatch(r"[!-~]{32,}", self.delivery_token)
                or self.delivery_token == token
                or self.delivery_token.encode() == self._key
                or not re.fullmatch(r"[1-9][0-9]{0,18}(,[1-9][0-9]{0,18})*", reviewers)
            ):
                raise AuthorReviewConfigError(
                    "Studio delivery requires a private repository, HTTPS live origin, independent operator token and comma-separated GitHub reviewer IDs."
                )
            self.reviewers = frozenset(map(int, reviewers.split(",")))
        from furatena.catalog._studio_preview import PreviewIssuer

        self.preview_issuer = None
        if env.get("FURA_STUDIO_PREVIEW_ORIGIN") or env.get("FURA_STUDIO_PREVIEW_SECRET"):
            self.preview_issuer = PreviewIssuer.from_environment(target, env)
            if (
                self.public_path
                or self.preview_issuer.origin == self.live_origin
                or self.preview_issuer.key
                in (self._key, token.encode(), self.delivery_token.encode())
            ):
                raise AuthorReviewConfigError(
                    "Use a private repository, separate preview origin and independent preview secret."
                )
        self.source_base = self.base
        self.api = GitHubAPI(target.repository, token)

    def _sign(self, *fields: object) -> str:
        message = json.dumps([self.target.repository, self.target.base_ref, self.base, *fields])
        return hmac.new(self._key, message.encode(), hashlib.sha256).hexdigest()

    def _branch(self, path: str) -> str:
        return (
            "furatena/studio/"
            + hashlib.sha256(f"{self.target.base_ref}\0{path}".encode()).hexdigest()[:32]
        )

    def _file(self, path: str) -> None:
        _require(
            _safe(path)
            and path.startswith(self.prefix + "/")
            and path.endswith(".md")
            and (not self.public_path or path == self.public_path)
        )

    def _paths(self, key: str) -> list[str]:
        if not key.startswith("["):
            self._file(key)
            return [key]
        paths = json.loads(key)
        _require(not self.public_path and isinstance(paths, list) and 2 <= len(paths) <= 20)
        _require(paths == sorted(paths) and json.dumps(paths) == key)
        for path in paths:
            self._file(path)
        _require(len({p.casefold() for p in paths}) == len(paths))
        return paths

    def _repository(self) -> None:
        repo = self.api.request("GET", "")
        _require(
            repo["full_name"] == self.target.repository
            and repo["private"] is (not self.public_path)
        )

    def _check_visibility(self, submission: ReviewSubmission) -> None:
        if not self.public_path:
            return
        from furatena.catalog.access import is_public_meta
        from furatena.catalog.patitas_bridge import split_frontmatter

        meta, _ = split_frontmatter(submission.source_text)
        if not (
            submission.public_eligible
            and self.public_path == submission.repository_path
            and meta.get("visibility") == "public"
            and meta.get("draft") is False
            and not meta.get("archived_at")
            and is_public_meta(meta)
        ):
            raise AuthorReviewError(
                "Public review is unavailable for this page.",
                rule_id="fura.studio_review.visibility",
                next_action="Use a private repository for unapproved or restricted source.",
            )

    def _ref(self, branch: str) -> str | None:
        ref = self.api.request("GET", "/git/ref/heads/" + quote(branch))
        if ref is None:
            return None
        _require(ref["ref"] == "refs/heads/" + branch and ref["object"]["type"] == "commit")
        return _sha(ref["object"]["sha"])

    def _verify_pull(
        self, pull: dict[str, Any], branch: str, head: str, *, observed: bool = False
    ) -> None:
        _require(
            (pull["state"] == "open" or (observed and pull["state"] == "closed"))
            and pull["base"]["ref"] == self.target.base_ref
            and pull["head"]["ref"] == branch
            and pull["head"]["sha"] == head
            and pull["head"]["repo"]["full_name"] == self.target.repository
            and pull["base"]["repo"]["full_name"] == self.target.repository
            and type(pull["number"]) is int
            and pull["number"] > 0
        )

    def _metadata(self, head: str) -> tuple[str, str, int]:
        commit = self.api.request("GET", "/git/commits/" + _sha(head))
        _require(commit["sha"] == head and len(commit["parents"]) == 1)
        payload = json.loads(commit["message"].split("\n\n")[-1])
        path, revision, signature = payload["path"], payload["revision"], payload["signature"]
        self._paths(path)
        note = payload.get("note", 0)
        _require(type(note) is int and note >= 0)
        expected = self._sign(
            f"commit-note-{note}" if note else "commit",
            path,
            revision,
            commit["parents"][0]["sha"],
            commit["tree"]["sha"],
        )
        _require(hmac.compare_digest(signature, expected))
        return path, revision, note

    def _commit(
        self,
        path: str,
        submission: ReviewSubmission,
        branch: str,
        head: str | None,
        *,
        note: int = 0,
    ) -> str:
        # Always derive the tree from the exact source base. Never include another local edit.
        base = self.api.request("GET", "/git/commits/" + self.source_base)
        _require(base["sha"] == self.source_base)
        tree = _sha(base["tree"]["sha"])
        new = self.api.request(
            "POST",
            "/git/trees",
            {
                "base_tree": tree,
                "tree": [
                    {
                        "path": filename,
                        "mode": "100644",
                        "type": "blob",
                        "content": source,
                    }
                    for filename, source in submission.files or ((path, submission.source_text),)
                ],
            },
        )
        updated = _sha(new["sha"])
        if updated == tree:
            raise _error(
                "This page already matches the base. No review change to submit.", conflict=True
            )
        if note:
            updated = self._note_tree(updated, path, note)
        return self._update_branch(path, submission.source_revision, branch, head, updated, note)

    def _note_tree(self, tree: str, path: str, number: int) -> str:
        """Generate only a new numbered fragment. Never replace an existing note."""
        _require(type(number) is int and number > 0)
        filename = f"{number}.changed.md"
        directory = tree
        for segment in ("changelog.d", filename):
            listing = self.api.request("GET", "/git/trees/" + directory)
            _require(listing["truncated"] is False)
            entry = next((entry for entry in listing["tree"] if entry["path"] == segment), None)
            if entry is None:
                break
            _require(segment == "changelog.d" and entry["type"] == "tree")
            directory = _sha(entry["sha"])
        name = (
            "release"
            if path.startswith("[")
            else PurePosixPath(path).stem.replace("-", " ").replace("_", " ")
        )
        result = self.api.request(
            "POST",
            "/git/trees",
            {
                "base_tree": tree,
                "tree": [
                    {
                        "path": "changelog.d/" + filename,
                        "type": "blob",
                        "mode": "100644",
                        "content": f"Updated the {name} documentation.\n",
                    }
                ],
            },
        )
        return _sha(result["sha"])

    def _add_note(self, path: str, revision: str, head: str, number: int) -> str:
        """Complete an opened draft once the server has allocated its pull number."""
        _require(
            type(number) is int
            and number > 0
            and self.towncrier
            and self._metadata(head) == (path, revision, 0)
        )
        branch = self._branch(path)
        current = self.api.request("GET", f"/pulls/{number}")
        self._verify_pull(current, branch, head)
        _require(current["number"] == number and current["draft"] is True)
        commit = self.api.request("GET", "/git/commits/" + _sha(head))
        _require(commit["sha"] == head)
        updated = self._note_tree(_sha(commit["tree"]["sha"]), path, number)
        return self._update_branch(path, revision, branch, head, updated, number)

    def _update_branch(
        self, path: str, revision: str, branch: str, head: str | None, updated: str, note: int
    ) -> str:
        parent = head or self.source_base
        metadata = json.dumps(
            {
                "path": path,
                "revision": revision,
                "note": note,
                "signature": self._sign(
                    f"commit-note-{note}" if note else "commit", path, revision, parent, updated
                ),
            }
        )
        result = self.api.request(
            "POST",
            "/git/commits",
            {
                "tree": updated,
                "parents": [parent],
                "message": (
                    "Review Studio release" if path.startswith("[") else "Review Studio page"
                )
                + "\n\n"
                + metadata,
            },
        )
        new_head = _sha(result["sha"])
        if head:
            self.api.request(
                "PATCH", "/git/refs/heads/" + branch, {"sha": new_head, "force": False}
            )
        else:
            self.api.request("POST", "/git/refs", {"ref": "refs/heads/" + branch, "sha": new_head})
        return new_head

    def upsert(self, submission: ReviewSubmission) -> ReviewRecord:
        return self._run(submission, status_only=False)

    def observe(self, submission: ReviewSubmission) -> ReviewRecord:
        return self._run(submission, status_only=True)

    def _run(self, submission: ReviewSubmission, *, status_only: bool) -> ReviewRecord:
        try:
            return self._submit(submission, status_only=status_only)
        except ValueError, TypeError, KeyError, IndexError, AttributeError:
            raise _error(
                "GitHub returned an unrecognized review or branch.", conflict=True
            ) from None

    def _submit(self, submission: ReviewSubmission, *, status_only: bool) -> ReviewRecord:
        path = submission.repository_path
        paths = self._paths(path)
        if len(paths) > 1 or submission.files:
            _require(
                len(paths) > 1
                and release_manifest(submission.files) == (path, submission.source_text)
            )
            sizes = [len(source.encode()) for _, source in submission.files]
            _require(max(sizes) <= 512 * 1024 and sum(sizes) <= 2 * 1024 * 1024)
            _require(source_revision(submission.source_text) == submission.source_revision)
        _require(
            submission.repository == self.target.repository
            and submission.base_ref == self.target.base_ref
            and len(submission.source_text.encode()) <= 1_000_000
        )
        self._check_visibility(submission)
        branch = self._branch(path)
        self._repository()
        query = urlencode(
            {
                "head": self.target.repository.split("/")[0] + ":" + branch,
                "state": "all",
                "sort": "created",
                "direction": "desc",
                "per_page": 1,
            }
        )
        pulls = self.api.request("GET", "/pulls?" + query)
        _require(isinstance(pulls, list))
        if status_only:
            if not pulls:
                raise _error("No GitHub review was found for this page.")
            return self._receipt(
                submission, pulls[0]["number"], pulls[0]["head"]["sha"], observed=True
            )
        head = self._ref(branch)
        previous = ""
        note = 0
        pull = pulls[0] if pulls and pulls[0]["state"] == "open" else None
        if pull:
            _require(head is not None)
            self._verify_pull(pull, branch, head or "")
        elif head and pulls and pulls[0]["head"]["sha"] == head:
            raise _error(
                "The previous review is closed. Retire its branch before resubmitting.",
                conflict=True,
            )
        if head:
            owner, previous, note = self._metadata(head)
            _require(owner == path and (not note or bool(pull and pull["number"] == note)))
        # A retry may finish a missing generated note on the same authenticated
        # draft after unrelated base changes. New source always requires the pin.
        base = self._ref(self.target.base_ref)
        _require(base is not None)
        if base != self.source_base:
            _require(
                bool(
                    pull
                    and head
                    and previous == submission.source_revision
                    and (note or not self.towncrier or pull.get("draft") is True)
                )
            )
        prior_head = head
        if not head or previous != submission.source_revision:
            note = pull["number"] if pull and (note or self.towncrier) else 0
            head = self._commit(path, submission, branch, head, note=note)
        if not pull:
            pull = self.api.request(
                "POST",
                "/pulls",
                {
                    "title": f"Review documentation release ({len(paths)} pages)"
                    if submission.files
                    else "Review documentation change to " + PurePosixPath(path).name,
                    "draft": True,
                    "head": branch,
                    "base": self.target.base_ref,
                    "body": "Submitted from Furatena Studio. Review the current commit before merging. "
                    "Obtain protected preview credentials separately.",
                },
            )
        if self.towncrier and not note:
            prior_head = head
            head = self._add_note(path, submission.source_revision, head, pull["number"])
        return self._receipt(
            submission, pull["number"], head, observed=False, prior_head=prior_head
        )

    def _protected_at(self, commit: str) -> bool:
        branch = self.target.base_ref
        policy = self.api.request("GET", "/branches/" + quote(branch, safe="") + "/protection")
        rules = policy["required_pull_request_reviews"]
        return (
            rules["dismiss_stale_reviews"] is True
            and rules["required_approving_review_count"] >= 1
            and policy["enforce_admins"]["enabled"] is True
            and not any(rules.get("bypass_pull_request_allowances", {}).values())
            and self._ref(branch) == commit
        )

    def can_deliver(self, head: str, merge: str, base: str) -> bool:
        """Require protected GitHub review and exactly the tree that was approved."""
        try:
            if not self._protected_at(merge):
                return False
            approved = self.api.request("GET", "/git/commits/" + _sha(head))
            merged = self.api.request("GET", "/git/commits/" + _sha(merge))
            parents = [row["sha"] for row in merged["parents"]]
            return bool(
                approved["sha"] == head
                and merged["sha"] == merge
                and parents in ([base], [base, head])
                and _sha(approved["tree"]["sha"]) == merged["tree"]["sha"]
            )
        except AuthorReviewError, KeyError, ValueError, TypeError, AttributeError:
            return False

    def _feedback(self, current: dict[str, Any], head: str) -> str:
        number = current["number"]
        user = current.get("user")
        author = user.get("id") if isinstance(user, dict) else None
        merged_at = None
        try:
            if current.get("merged") is True:
                merged_at = datetime.fromisoformat(str(current.get("merged_at")))
                if merged_at.tzinfo is None:
                    return "unavailable"
            reviews = self.api.request("GET", f"/pulls/{number}/reviews?per_page=100")
        except AuthorReviewError, ValueError:
            # A failed lookup does not invalidate the saved page or the merge receipt.
            return "unavailable"
        return _review_status(reviews, head, author, merged_at=merged_at, reviewers=self.reviewers)

    def _receipt(
        self,
        submission: ReviewSubmission,
        number: int,
        head: str,
        *,
        observed: bool,
        prior_head: str | None = None,
    ) -> ReviewRecord:
        _require(type(number) is int and number > 0)
        branch = self._branch(submission.repository_path)
        current = self.api.request("GET", f"/pulls/{number}")
        # GitHub may briefly report the previous PR head after accepting a branch
        # update. Only retry reads of that exact old head, never replay the write.
        if prior_head and prior_head != head:
            for delay in (0.25, 0.5, 1.0, 2.0):
                if current["head"]["sha"] != prior_head or current["state"] != "open":
                    break
                self._verify_pull(current, branch, prior_head)
                time.sleep(delay)
                current = self.api.request("GET", f"/pulls/{number}")
        self._verify_pull(current, branch, head, observed=observed)
        _require(current["number"] == number)
        if observed:
            _require(
                self._metadata(head)[:2] == (submission.repository_path, submission.source_revision)
            )
        review_status = ""
        if current["state"] == "open":
            if current.get("draft") is True:
                review_status = "draft"
            elif current.get("draft") is not False:
                review_status = "unavailable"
            elif not observed:
                review_status = "ready"
            else:
                review_status = self._feedback(current, head)
                # Feedback is useful only while the same revision is still under review.
                current = self.api.request("GET", f"/pulls/{number}")
                self._verify_pull(current, branch, head)
                _require(current["number"] == number and current.get("draft") is False)
        merged = current.get("merged") is True
        merge_commit = ""
        if merged:
            _require(current["state"] == "closed")
            merge_commit = _sha(current["merge_commit_sha"])
            self._sources(submission.repository_path, merge_commit, submission.source_revision)
            if self.live_origin and observed:
                review_status = self._feedback(current, head)

        token = head + "." + self._sign("preview", number, submission.source_revision, head)
        return ReviewRecord(
            pull_number=number,
            repository=self.target.repository,
            base_ref=self.target.base_ref,
            source_key=submission.source_key,
            slug=submission.slug,
            head_revision=submission.source_revision,
            source_text=submission.source_text,
            state=current["state"],
            merged=merged,
            merge_commit=merge_commit,
            review_status=review_status,
            review_required=True,
            opened_remotely=True,
            preview_token=token if current["state"] == "open" else "",
            submitters=((submission.source_revision, submission.actor),),
            approvals=(),
            invalidated_revisions=(),
            head_commit=head,
        )

    def _sources(self, key: str, head: str, revision: str) -> tuple[tuple[str, str], ...]:
        files = tuple((path, self._source(path, head)) for path in self._paths(key))
        text = release_manifest(files)[1] if len(files) > 1 else files[0][1]
        _require(source_revision(text) == revision)
        return files

    def _source(self, path: str, head: str) -> str:
        file = self.api.request("GET", "/contents/" + quote(path) + "?ref=" + head)
        _require(file["type"] == "file" and file["path"] == path and file["encoding"] == "base64")
        return base64.b64decode(file["content"]).decode()

    def read_preview(self, number: int, revision: str, token: str) -> PreviewRead:
        head, _, signature = token.partition(".")
        if not (
            _SHA.fullmatch(head)
            and signature.isascii()
            and hmac.compare_digest(signature, self._sign("preview", number, revision, head))
        ):
            return PreviewRead("unauthorized", number, revision, "", "")
        try:
            self._repository()
            pull = self.api.request("GET", f"/pulls/{number}")
            _require(pull["number"] == number)
            if pull["state"] != "open" or pull["head"]["sha"] != head:
                return PreviewRead("absent", number, revision, "", "")
            path, actual, _ = self._metadata(head)
            _require(actual == revision)
            self._verify_pull(pull, self._branch(path), head)
            _require(self._ref(self._branch(path)) == head)
            files = self._sources(path, head, revision)
            if len(files) > 1:
                _require(self._ref(self._branch(path)) == head)
                return PreviewRead("current", number, revision, revision, "", files)
            return PreviewRead("current", number, revision, revision, files[0][1])
        except AuthorReviewError, ValueError, TypeError, KeyError, IndexError, AttributeError:
            return PreviewRead("absent", number, revision, "", "")

    def get(self, pull_number: int) -> ReviewRecord | None:
        # No local gate can authorize a remote merge. Read the PR on GitHub.
        return None

    def approve(
        self, pull_number: int, source_revision: str, *, reviewer: str
    ) -> tuple[ReviewRecord, bool]:
        raise _error("Review the current commit directly on GitHub before merging.", conflict=True)
