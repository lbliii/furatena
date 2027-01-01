"""Role-based access model for catalog mounts and pages."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from furatena.catalog.exceptions import AccessPolicyError
from furatena.catalog.models import _FrozenMeta


class AccessRole(StrEnum):
    """Built-in roles ordered from least to most privileged."""

    ANONYMOUS = "anonymous"
    READER = "reader"
    CONTRIBUTOR = "contributor"
    PUBLISHER = "publisher"
    ADMIN = "admin"


class AccessPermission(StrEnum):
    """Permission names used by browser, export, authoring, and agent surfaces."""

    READ = "read"
    SEARCH = "search"
    RETRIEVE = "retrieve"
    EXPORT = "export"
    AUTHOR = "author"
    PUBLISH = "publish"
    CONFIGURE = "configure"
    ADMINISTER = "administer"


_ROLE_RANK = {
    AccessRole.ANONYMOUS: 0,
    AccessRole.READER: 1,
    AccessRole.CONTRIBUTOR: 2,
    AccessRole.PUBLISHER: 3,
    AccessRole.ADMIN: 4,
}

_PERMISSION_MIN_ROLE = {
    AccessPermission.READ: AccessRole.ANONYMOUS,
    AccessPermission.SEARCH: AccessRole.ANONYMOUS,
    AccessPermission.RETRIEVE: AccessRole.ANONYMOUS,
    AccessPermission.EXPORT: AccessRole.ANONYMOUS,
    AccessPermission.AUTHOR: AccessRole.CONTRIBUTOR,
    AccessPermission.PUBLISH: AccessRole.PUBLISHER,
    AccessPermission.CONFIGURE: AccessRole.ADMIN,
    AccessPermission.ADMINISTER: AccessRole.ADMIN,
}

_VISIBILITY_READ_MIN_ROLE = {
    "public": AccessRole.ANONYMOUS,
    "unlisted": AccessRole.READER,
    "internal": AccessRole.READER,
    "private": AccessRole.READER,
    "draft": AccessRole.CONTRIBUTOR,
    "archived": AccessRole.ADMIN,
}

_AUTHOR_OPERATION_PERMISSION = {
    "status": AccessPermission.AUTHOR,
    "validate": AccessPermission.AUTHOR,
    "read": AccessPermission.AUTHOR,
    "new": AccessPermission.AUTHOR,
    "apply_edit": AccessPermission.AUTHOR,
    "save_source": AccessPermission.AUTHOR,
    "draft": AccessPermission.AUTHOR,
    "publish": AccessPermission.PUBLISH,
    "unpublish": AccessPermission.PUBLISH,
    "archive": AccessPermission.ADMINISTER,
    "inspect_publication_impact": AccessPermission.PUBLISH,
    "submit_review": AccessPermission.AUTHOR,
}


@dataclass(frozen=True, slots=True)
class AccessSubject:
    """The actor and groups used to evaluate catalog access."""

    actor: str = "anonymous"
    roles: frozenset[AccessRole] = field(default_factory=lambda: frozenset({AccessRole.ANONYMOUS}))
    teams: frozenset[str] = frozenset()

    @classmethod
    def anonymous(cls) -> AccessSubject:
        return cls()

    @classmethod
    def from_values(
        cls,
        *,
        actor: str = "",
        roles: object = (),
        teams: object = (),
    ) -> AccessSubject:
        normalized_roles = _normalize_roles(roles)
        if not normalized_roles:
            normalized_roles = frozenset({AccessRole.ANONYMOUS})
        return cls(
            actor=actor.strip() or "anonymous",
            roles=normalized_roles,
            teams=frozenset(_normalize_strings(teams)),
        )

    def has_role_at_least(self, role: AccessRole) -> bool:
        return any(_ROLE_RANK[item] >= _ROLE_RANK[role] for item in self.roles)


@dataclass(frozen=True, slots=True)
class AccessPolicy:
    """Access requirements declared on a mount or page."""

    visibility: str = "public"
    roles: frozenset[AccessRole] = frozenset()
    teams: frozenset[str] = frozenset()
    admin_only: bool = False

    @classmethod
    def from_mapping(
        cls,
        raw: Mapping[str, Any] | None,
        *,
        default_visibility: str = "public",
    ) -> AccessPolicy:
        if raw is not None and not isinstance(raw, Mapping):
            raise AccessPolicyError(
                "Declare mount or page access constraints inside a source mapping."
            )
        data = raw or {}
        access = data.get("access", {})
        if not isinstance(access, Mapping):
            raise AccessPolicyError("Declare access as a mapping of page or mount constraints.")
        unknown = access.keys() - {"visibility", "roles", "teams", "admin_only"}
        if unknown:
            names = ", ".join(sorted(map(str, unknown)))
            raise AccessPolicyError(
                f"Remove or correct these unrecognized fields in the access mapping: {names}."
            )
        if "visibility" in access and (
            not isinstance(access["visibility"], str) or not access["visibility"].strip()
        ):
            raise AccessPolicyError(
                "Declare access.visibility as a nonempty visibility name in the source."
            )
        # A nested rule can restrict a lifecycle boundary, never lower it.
        # Compare all declarations for mounts and pages, including legacy flags.
        declared = [
            str(value).strip().lower()
            for value in (data.get("visibility"), access.get("visibility"))
            if value
        ]
        if _truthy(data.get("draft")):
            declared.append("draft")
        if data.get("archived_at"):
            declared.append("archived")
        visibility = max(
            declared,
            key=lambda name: _ROLE_RANK[_VISIBILITY_READ_MIN_ROLE.get(name, AccessRole.ADMIN)],
            default=str(default_visibility or "public").strip().lower(),
        )
        if not access and "admin_only" not in data:
            return cls(visibility=visibility or "public")
        teams = _declared_names(access, "teams")
        role_names = _declared_names(access, "roles")
        try:
            roles = frozenset(AccessRole(name) for name in role_names)
        except ValueError as exc:
            supported = ", ".join(role.value for role in AccessRole)
            raise AccessPolicyError(
                f"Declare only recognized roles in access.roles. Supported roles are {supported}."
            ) from exc
        admin_only = _declared_admin_only(data)
        if "admin_only" in access:
            admin_only = _declared_admin_only(access) or admin_only
        if admin_only:
            roles = frozenset({AccessRole.ADMIN})
        return cls(
            visibility=visibility or "public",
            roles=roles,
            teams=frozenset(teams),
            admin_only=admin_only,
        )

    @classmethod
    def from_page_meta(cls, meta: Mapping[str, Any]) -> AccessPolicy:
        # The common case has no policy declarations. Check the current
        # metadata every time, including on edits. DocNode stores that metadata
        # in _FrozenMeta, which keeps dict lookup and only blocks mutation.
        # Other mappings, subclasses, and declared constraints use the parser.
        if (
            cls is AccessPolicy
            and type(meta) in (dict, _FrozenMeta)
            and "access" not in meta
            and "visibility" not in meta
            and "admin_only" not in meta
            and "draft" not in meta
            and "archived_at" not in meta
        ):
            return _DEFAULT_PAGE_POLICY
        return cls.from_mapping(meta, default_visibility="public")

    @classmethod
    def from_mount_dict(cls, raw: Mapping[str, Any]) -> AccessPolicy:
        return cls.from_mapping(raw, default_visibility="public")

    def to_meta(self) -> dict[str, object]:
        return {
            "visibility": self.visibility,
            "roles": [role.value for role in sorted(self.roles, key=lambda item: _ROLE_RANK[item])],
            "teams": sorted(self.teams),
            "admin_only": self.admin_only,
        }


_DEFAULT_PAGE_POLICY = AccessPolicy()


@dataclass(frozen=True, slots=True)
class AccessDecision:
    """Result of evaluating one permission against one policy."""

    allowed: bool
    permission: AccessPermission
    required_role: AccessRole
    reason: str


@dataclass(frozen=True, slots=True)
class AccessEvaluationService:
    """Shared catalog access entry point for browser, export, and agent surfaces."""

    def mount_decision(
        self,
        catalog: Any,
        mount: Any,
        subject: AccessSubject | None = None,
        *,
        permission: AccessPermission | str = AccessPermission.READ,
    ) -> AccessDecision:
        policy = (
            getattr(mount, "access", None)
            if not isinstance(mount, str)
            else catalog.mount_access_policy(mount)
        )
        if policy is None:
            return _missing_mount_decision(permission)
        return evaluate_access(policy, subject, permission=permission)

    def node_decision(
        self,
        catalog: Any,
        node: Any,
        subject: AccessSubject | None = None,
        *,
        permission: AccessPermission | str = AccessPermission.READ,
    ) -> AccessDecision:
        mount_decision = self.mount_decision(
            catalog,
            str(getattr(node, "mount", "")),
            subject,
            permission=permission,
        )
        if not mount_decision.allowed:
            return mount_decision
        policy = catalog.node_access_policy(node)
        return evaluate_access(policy, subject, permission=permission)

    def filter_nodes(
        self,
        catalog: Any,
        nodes: Any,
        *,
        subject: AccessSubject | None = None,
        permission: AccessPermission | str = AccessPermission.READ,
        include_private: bool = False,
    ) -> list[Any]:
        items = list(nodes)
        if include_private:
            return items
        if hasattr(catalog, "mount_access_policy") and hasattr(catalog, "node_access_policy"):
            # One subject and permission per batch. Resolve each mount once,
            # but still read every permitted page's complete policy.
            mounts: dict[str, bool] = {}
            policies: dict[AccessPolicy, bool] = {}
            allowed: list[Any] = []
            default_allowed = evaluate_access(
                _DEFAULT_PAGE_POLICY, subject, permission=permission
            ).allowed
            for node in items:
                mount = str(getattr(node, "mount", ""))
                if mount not in mounts:
                    mounts[mount] = self.mount_decision(
                        catalog, mount, subject, permission=permission
                    ).allowed
                if not mounts[mount]:
                    continue
                policy = catalog.node_access_policy(node)
                if policy is _DEFAULT_PAGE_POLICY:
                    if default_allowed:
                        allowed.append(node)
                    continue
                if policy not in policies:
                    policies[policy] = evaluate_access(
                        policy, subject, permission=permission
                    ).allowed
                if policies[policy]:
                    allowed.append(node)
            return allowed
        if hasattr(catalog, "can_access_node"):
            return [
                node
                for node in items
                if catalog.can_access_node(node, subject, permission=permission)
            ]
        return public_nodes(items)


ACCESS_EVALUATOR = AccessEvaluationService()


def evaluate_access(
    policy: AccessPolicy,
    subject: AccessSubject | None = None,
    *,
    permission: AccessPermission | str = AccessPermission.READ,
) -> AccessDecision:
    """Evaluate a role/team policy for one permission."""
    actor = subject or AccessSubject.anonymous()
    normalized_permission = _normalize_permission(permission)
    required_role = required_role_for(policy, normalized_permission)
    if policy.admin_only and not actor.has_role_at_least(AccessRole.ADMIN):
        return AccessDecision(False, normalized_permission, AccessRole.ADMIN, "admin-only surface")
    if not actor.has_role_at_least(required_role):
        return AccessDecision(
            False,
            normalized_permission,
            required_role,
            f"requires role {required_role.value}",
        )
    if policy.roles and not _has_any_allowed_role(actor, policy.roles):
        allowed = ", ".join(
            role.value for role in sorted(policy.roles, key=lambda item: _ROLE_RANK[item])
        )
        return AccessDecision(
            False, normalized_permission, required_role, f"requires one of roles: {allowed}"
        )
    if policy.teams and AccessRole.ADMIN not in actor.roles and not (policy.teams & actor.teams):
        return AccessDecision(False, normalized_permission, required_role, "requires matching team")
    return AccessDecision(True, normalized_permission, required_role, "allowed")


def required_role_for(policy: AccessPolicy, permission: AccessPermission | str) -> AccessRole:
    """Return the minimum built-in role for a policy and permission."""
    normalized_permission = _normalize_permission(permission)
    permission_role = _PERMISSION_MIN_ROLE[normalized_permission]
    visibility_role = _VISIBILITY_READ_MIN_ROLE.get(policy.visibility, AccessRole.ADMIN)
    if normalized_permission in {
        AccessPermission.READ,
        AccessPermission.SEARCH,
        AccessPermission.RETRIEVE,
        AccessPermission.EXPORT,
    }:
        return _max_role(permission_role, visibility_role)
    return permission_role


def can_access(
    policy: AccessPolicy,
    subject: AccessSubject | None = None,
    *,
    permission: AccessPermission | str = AccessPermission.READ,
) -> bool:
    return evaluate_access(policy, subject, permission=permission).allowed


def author_permission_for(operation: str) -> AccessPermission:
    """Return the permission required by one author operation."""
    normalized = str(operation).strip().lower()
    try:
        return _AUTHOR_OPERATION_PERMISSION[normalized]
    except KeyError as exc:
        raise AccessPolicyError(
            f"unknown author operation: {operation}",
            operation=normalized,
        ) from exc


def evaluate_author_access(
    operation: str,
    policy: AccessPolicy,
    subject: AccessSubject | None = None,
) -> AccessDecision:
    """Evaluate the shared CLI, browser, and MCP author policy."""
    return evaluate_access(
        policy,
        subject,
        permission=author_permission_for(operation),
    )


def accessible_nodes(
    catalog: Any,
    nodes: Any,
    *,
    subject: AccessSubject | None = None,
    permission: AccessPermission | str = AccessPermission.READ,
    include_private: bool = False,
) -> list[Any]:
    """Filter nodes through the shared browser/export/agent access service."""
    return ACCESS_EVALUATOR.filter_nodes(
        catalog,
        nodes,
        subject=subject,
        permission=permission,
        include_private=include_private,
    )


def _missing_mount_decision(permission: AccessPermission | str) -> AccessDecision:
    normalized_permission = _normalize_permission(permission)
    return AccessDecision(
        False,
        normalized_permission,
        AccessRole.ADMIN,
        "mount not found",
    )


def _normalize_permission(permission: AccessPermission | str) -> AccessPermission:
    if isinstance(permission, AccessPermission):
        return permission
    return AccessPermission(str(permission).strip().lower())


def _max_role(first: AccessRole, second: AccessRole) -> AccessRole:
    return first if _ROLE_RANK[first] >= _ROLE_RANK[second] else second


def _has_any_allowed_role(subject: AccessSubject, allowed: frozenset[AccessRole]) -> bool:
    return any(subject.has_role_at_least(role) for role in allowed)


def _declared_names(access: Mapping[str, Any], field: str) -> tuple[str, ...]:
    raw = access.get(field, ())
    if isinstance(raw, str):
        values = raw.split(",")
    elif isinstance(raw, Iterable) and not isinstance(raw, (bytes, bytearray, Mapping)):
        values = raw
    else:
        raise AccessPolicyError(
            f"Declare access.{field} as names in a list or comma-separated string."
        )
    names = []
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise AccessPolicyError(f"Every name in access.{field} must be a nonempty string.")
        names.append(value.strip().lower())
    return tuple(names)


def _declared_admin_only(mapping: Mapping[str, Any]) -> bool:
    value = mapping.get("admin_only", False)
    if isinstance(value, bool):
        return value
    if type(value) is int and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        token = value.strip().lower()
        if token in {"1", "true", "yes", "on"}:
            return True
        if token in {"0", "false", "no", "off"}:
            return False
    raise AccessPolicyError("Declare admin_only as a recognized true or false value.")


def _normalize_roles(raw: object) -> frozenset[AccessRole]:
    roles: set[AccessRole] = set()
    for item in _normalize_strings(raw):
        try:
            roles.add(AccessRole(item))
        except ValueError:
            continue
    return frozenset(roles)


def _normalize_strings(raw: object) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return tuple(item.strip().lower() for item in raw.split(",") if item.strip())
    if isinstance(raw, Iterable) and not isinstance(raw, Mapping):
        return tuple(str(item).strip().lower() for item in raw if str(item).strip())
    return (str(raw).strip().lower(),) if str(raw).strip() else ()


def _truthy(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


# Lifecycle states that keep a page out of every public surface.
PRIVATE_VISIBILITIES = frozenset({"private", "internal", "draft", "unlisted", "archived"})


def is_public_meta(meta: dict[str, Any]) -> bool:
    """Return whether front matter is safe for public output surfaces."""
    if _is_private(meta):
        return False
    policy = AccessPolicy.from_page_meta(meta)
    return (
        not policy.admin_only
        and not policy.roles
        and not policy.teams
        and required_role_for(policy, AccessPermission.READ) == AccessRole.ANONYMOUS
    )


def is_public_node(node: Any) -> bool:
    """Return whether a catalog node is safe for public output surfaces."""
    return is_public_meta(getattr(node, "meta", {}) or {})


def public_nodes(nodes: Any) -> list[Any]:
    """Filter catalog nodes down to public lifecycle state."""
    return [node for node in nodes if is_public_node(node)]


def visibility_state(meta: dict[str, Any]) -> str:
    """Return normalized lifecycle visibility for front matter."""
    raw = str(meta.get("visibility") or "").strip().lower()
    if raw:
        return raw
    if _truthy(meta.get("draft")):
        return "draft"
    if meta.get("archived_at"):
        return "archived"
    return "public"


def _is_private(meta: dict[str, Any]) -> bool:
    return visibility_state(meta) in PRIVATE_VISIBILITIES
