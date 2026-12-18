"""One diagnostic type and one adapter for Chirp contract issues.

Every diagnostic carries an owner, taken from Chirp's origin-based
ownership. User-facing commands show what the site author can act on
(for_site_author); framework-owned findings belong to Furatena's own
checks.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from chirp.contracts import Owner, Severity

__all__ = [
    "Diagnostic",
    "Owner",
    "for_site_author",
    "from_chirp_issue",
    "visible_to_site_author",
]


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """Machine-readable diagnostic emitted by a fura command."""

    severity: str
    message: str
    owner: Owner = Owner.APP
    source_path: str | None = None
    line: int | None = None
    mount: str | None = None
    node_id: str | None = None
    rule_id: str | None = None
    next_action: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "severity": self.severity,
            "message": self.message,
            "owner": self.owner.value,
        }
        for key in ("source_path", "line", "mount", "node_id", "rule_id", "next_action"):
            value = getattr(self, key)
            if value is not None:
                payload[key] = value
        return payload


def from_chirp_issue(issue: Any) -> Diagnostic:
    """Adapt one Chirp contract issue, keeping the owner Chirp assigned."""
    category = str(issue.category or "contract")
    owner = issue.owner if isinstance(issue.owner, Owner) else Owner.APP
    subject = "Chirp" if owner is Owner.CHIRP else "Furatena" if owner is Owner.FRAMEWORK else None
    if issue.severity is Severity.INFO:
        fallback = None
    elif subject is None:
        fallback = "Fix the " + category.replace("_", " ") + " contract and rerun fura check."
    else:
        fallback = "This comes from " + subject + "'s own files, not your site."
    return Diagnostic(
        severity=issue.severity.value,
        message=issue.message,
        owner=owner,
        source_path=issue.template or issue.route,
        rule_id="chirp." + category,
        next_action=issue.details or fallback,
    )


def visible_to_site_author(diagnostic: Diagnostic) -> bool:
    """Whether a site author should see *diagnostic*.

    App-owned findings, and every error whatever its owner, because a broken
    framework template still breaks the site.
    """
    return diagnostic.owner is Owner.APP or diagnostic.severity == Severity.ERROR.value


def for_site_author(diagnostics: Iterable[Diagnostic]) -> tuple[Diagnostic, ...]:
    return tuple(d for d in diagnostics if visible_to_site_author(d))
