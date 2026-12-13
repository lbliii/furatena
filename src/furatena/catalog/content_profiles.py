"""Opt-in editorial conventions. A profile never changes Markdown or page identity."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING, Any

from furatena.catalog.exceptions import CatalogConfigError

if TYPE_CHECKING:
    from collections.abc import Iterable

    from furatena.catalog.lifecycle import SourceLifecycleRecord
    from furatena.catalog.models import DocNode

_NAME = re.compile(r"[a-z][a-z0-9_-]*")


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


@dataclass(frozen=True, slots=True)
class SectionRule:
    role: str
    title: str = ""
    aliases: tuple[str, ...] = ()
    required: bool = False
    repeatable: bool = False

    @property
    def label(self) -> str:
        return self.title or self.role.replace("_", " ").replace("-", " ").capitalize()

    @property
    def terms(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                (self.role.replace("_", " ").replace("-", " "), self.label, *self.aliases)
            )
        )


@dataclass(frozen=True, slots=True)
class ContentProfile:
    name: str
    sections: tuple[SectionRule, ...]
    severity: str = "warning"

    def outline(self) -> str:
        return "".join(f"\n## {rule.label}\n" for rule in self.sections)

    def match(self, heading: str) -> SectionRule | None:
        key = normalize(heading)
        fallback = None
        for rule in self.sections:
            if not rule.title:
                fallback = rule
            elif any(key == normalize(name) for name in (rule.title, *rule.aliases)):
                return rule
        return fallback


def starters() -> dict[str, ContentProfile]:
    prerequisites = SectionRule(
        "prerequisites", "Prerequisites", ("Before you begin", "Requirements"), required=True
    )
    procedure = SectionRule("procedure", required=True, repeatable=True)
    verification = SectionRule(
        "verification", "Verify your work", ("Verification", "Check the result"), required=True
    )
    explanation = SectionRule("explanation", "How it works", ("What's happening",))
    next_steps = SectionRule("next_steps", "Next steps", ("Where to go next", "See also"))
    profiles = (
        ContentProfile(
            "tutorial",
            (
                SectionRule(
                    "outcome", "What you'll build", ("What you will build",), required=True
                ),
                prerequisites,
                procedure,
                explanation,
                verification,
                next_steps,
            ),
        ),
        ContentProfile(
            "how-to", (replace(prerequisites, required=False), procedure, verification, next_steps)
        ),
        ContentProfile(
            "explanation",
            (
                SectionRule("context", "Context"),
                replace(explanation, required=True),
                SectionRule("tradeoffs", "Trade-offs"),
                next_steps,
            ),
        ),
        ContentProfile(
            "reference",
            (
                SectionRule("syntax", "Syntax", required=True),
                SectionRule("parameters", "Parameters", ("Options",)),
                SectionRule("returns", "Returns"),
                SectionRule("examples", "Examples", ("Example",), repeatable=True),
            ),
        ),
        ContentProfile(
            "troubleshooting",
            (
                SectionRule("symptoms", "Symptoms", required=True),
                SectionRule("cause", "Cause", required=True),
                SectionRule("resolution", "Resolution", ("Fix",), required=True),
                verification,
            ),
        ),
        ContentProfile(
            "migration",
            (
                SectionRule("changes", "What changed", ("Key differences",), required=True),
                replace(prerequisites, required=False),
                procedure,
                replace(verification, aliases=(*verification.aliases, "Verify migration")),
                SectionRule("rollback", "Rollback"),
                next_steps,
            ),
        ),
    )
    return {p.name: p for p in profiles}


def _name(value: object, where: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise CatalogConfigError(
            f"Start {where} with a lowercase letter and use only lowercase letters, digits, underscores or hyphens."
        )
    return value


def _label(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise CatalogConfigError(f"Give {where} a nonempty label on one line.")
    return value.strip()


def _validate(name: str, rules: tuple[SectionRule, ...]) -> None:
    seen: dict[str, str] = {}
    for rule in rules:
        if not rule.title and (rule.aliases or not rule.repeatable):
            raise CatalogConfigError(
                f"Give {name}.{rule.role} a title or make it repeatable without aliases."
            )
        for label in (rule.title, *rule.aliases):
            key = normalize(label)
            if key in seen and seen[key] != rule.role:
                raise CatalogConfigError(
                    f"Assign {label or '(free section)'} to only one role in profiles.{name}."
                )
            seen[key] = rule.role


def _fields(value: object, allowed: set[str], where: str) -> dict[str, Any]:
    if not isinstance(value, dict) or value.keys() - allowed:
        raise CatalogConfigError(
            f"Use a mapping for {where} with only these fields — {', '.join(sorted(allowed))}."
        )
    return {str(key): field for key, field in value.items()}


def parse_profiles(raw: object) -> dict[str, ContentProfile]:
    """Replace a starter, inherit selected roles from one, or disable a profile."""
    profiles = starters()
    if not isinstance(raw, dict):
        raise CatalogConfigError("Set profiles to a mapping of names to conventions.")
    for key, value in raw.items():
        name = _name(key, "profile")
        if value is False:
            profiles.pop(name, None)
            continue
        value = _fields(value, {"extends", "sections", "severity"}, f"profiles.{name}")
        base = None
        if "extends" in value:
            parent = _name(value["extends"], f"profiles.{name}.extends")
            base = starters().get(parent)
            if base is None:
                raise CatalogConfigError(
                    f"Choose a built-in starter for profiles.{name}.extends instead of {parent!r}."
                )
        severity = value.get("severity", "warning")
        if severity not in ("warning", "error"):
            raise CatalogConfigError(f"Set profiles.{name}.severity to either warning or error.")
        rules = {s.role: s for s in base.sections} if base else {}
        changes = value.get("sections", [])
        if not isinstance(changes, list) or not (rules or changes):
            raise CatalogConfigError(
                f"Provide a list of sections for profiles.{name} or inherit sections from a starter."
            )
        changed: set[str] = set()
        for item in changes:
            item = _fields(
                item,
                {"role", "title", "required", "repeatable", "aliases"},
                f"profiles.{name}.sections",
            )
            role = _name(item.get("role"), f"profiles.{name}.role")
            if role in changed:
                raise CatalogConfigError(f"Define the role {role!r} only once in profiles.{name}.")
            changed.add(role)
            rule = rules.get(role, SectionRule(role))
            where = f"profiles.{name}.{role}"
            for flag in ("required", "repeatable"):
                if flag in item and not isinstance(item[flag], bool):
                    raise CatalogConfigError(
                        f"Set {where}.{flag} to the boolean value true or false."
                    )
            aliases = rule.aliases
            if "aliases" in item:
                if not isinstance(item["aliases"], list):
                    raise CatalogConfigError(
                        f"Provide a list of heading labels for {where}.aliases."
                    )
                aliases = tuple(_label(label, where) for label in item["aliases"])
            rules[role] = SectionRule(
                role,
                _label(item["title"], where) if "title" in item else rule.title,
                aliases,
                item.get("required", rule.required),
                item.get("repeatable", rule.repeatable),
            )
        sections = tuple(rules.values())
        _validate(name, sections)
        profiles[name] = ContentProfile(name, sections, severity)
    return profiles


@dataclass(frozen=True, slots=True)
class Finding:
    code: str
    message: str
    role: str = ""
    line: int | None = None


@dataclass(frozen=True, slots=True)
class MatchedHeading:
    role: str
    heading: str
    line: int


@dataclass(frozen=True, slots=True)
class Assessment:
    profile: str
    severity: str
    matches: tuple[MatchedHeading, ...]
    findings: tuple[Finding, ...]


def assess(
    profiles: dict[str, ContentProfile], name: object, body: str, *, offset: int = 0
) -> Assessment:
    """Interpret top-level H2s in Markdown. Never inspect code or quoted examples."""
    from patitas import extract_text, parse
    from patitas.nodes import Heading

    profile = profiles.get(name) if isinstance(name, str) else None
    if not profile:
        return Assessment(
            str(name),
            "error",
            (),
            (Finding("unknown", f"Unknown or disabled content profile {name!r}"),),
        )
    matches: list[MatchedHeading] = []
    findings: list[Finding] = []
    seen: set[str] = set()
    last: SectionRule | None = None
    blocks = parse(body).children
    for i, block in enumerate(blocks):
        if not isinstance(block, Heading) or block.level != 2:
            continue
        heading = extract_text(block, source=body).strip()
        rule = profile.match(heading)
        if not rule:
            continue
        line = block.location.lineno + offset
        matches.append(MatchedHeading(rule.role, heading, line))
        if rule.role in seen and not rule.repeatable:
            findings.append(Finding("duplicate", f"Use one {rule.label} section", rule.role, line))
        elif last and profile.sections.index(rule) < profile.sections.index(last):
            findings.append(
                Finding("order", f"Move {heading} before {last.label}", rule.role, line)
            )
        else:
            last = rule
        seen.add(rule.role)
        following = blocks[i + 1] if i + 1 < len(blocks) else None
        if rule.required and (
            following is None or (isinstance(following, Heading) and following.level <= 2)
        ):
            findings.append(Finding("empty", f"Add content under {heading}", rule.role, line))
    for rule in profile.sections:
        if rule.required and rule.role not in seen:
            findings.append(Finding("missing", f"Add a {rule.label} section", rule.role))
    return Assessment(profile.name, profile.severity, tuple(matches), tuple(findings))


def profile_report(
    profiles: dict[str, ContentProfile], records: Iterable[SourceLifecycleRecord]
) -> dict[str, Any]:
    """Local author report, including drafts. Never include source bodies."""
    pages = []
    total = 0
    for record in records:
        total += 1
        if "profile" not in record.meta:
            continue
        analysis = assess(profiles, record.meta["profile"], record.body, offset=record.body_offset)
        pages.append({"mount": record.mount, "source": record.source_path, **asdict(analysis)})
    return {
        "profiles": {name: asdict(p) for name, p in profiles.items()},
        "total": total,
        "profiled": len(pages),
        "conforming": sum(not page["findings"] for page in pages),
        "pages": pages,
    }


def studio_guidance(profiles: dict[str, ContentProfile], source: str) -> dict[str, Any] | None:
    """Review the supplied editor revision, including unsaved or rejected drafts."""
    from furatena.catalog.exceptions import ContentParseError
    from furatena.catalog.sources.parse import parse_source_text

    try:
        meta, body = parse_source_text(source, content_format="patitas-markdown")
    except ContentParseError:
        # Save diagnostics report malformed front matter. Never infer a profile.
        return None
    if "profile" not in meta:
        return None
    offset = source.count("\n", 0, source.rfind(body)) if body else 0
    result = assess(profiles, meta["profile"], body, offset=offset)
    profile = profiles.get(result.profile)
    outline = []
    if profile:
        for rule in profile.sections:
            headings = [m.heading for m in result.matches if m.role == rule.role]
            outline.append(
                {"label": rule.label, "required": rule.required, "headings": ", ".join(headings)}
            )
    return {**asdict(result), "outline": outline}


def search_rules(node: DocNode, profiles: dict[str, ContentProfile]) -> dict[str, SectionRule]:
    """Join roles to rendered H2 anchors, never synthesizing new reader URLs."""
    name = node.meta.get("profile")
    profile = profiles.get(name) if isinstance(name, str) else None
    if not profile or not node.content_ir:
        return {}
    return {
        h.anchor: rule
        for h in node.content_ir.headings
        if h.level == 2 and h.anchor and (rule := profile.match(h.text))
    }
