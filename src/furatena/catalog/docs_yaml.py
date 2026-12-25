"""Validate ``docs.yaml`` once, where it is read.

Every problem becomes a :class:`CatalogConfigError` that names the file, the key
path, and the line when the YAML source provides one, plus what was expected and
what was found.
"""

from __future__ import annotations

import difflib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from furatena.catalog.exceptions import CatalogConfigError

# Top-level keys ``load_docs_config`` reads. Keep in sync with the loader.
TOP_LEVEL_KEYS: dict[str, str] = {
    "brand": "setting",
    "catalog": "mapping",
    "compose": "mapping",
    "delivery": "mapping",
    "enterprise": "mapping",
    "extras": "mapping",
    "i18n": "mapping",
    "identity": "mapping",
    "inventories": "path",
    "locales": "path",
    "locales_dir": "path",
    "mounts": "list",
    "overrides": "mapping",
    "presentation": "mapping",
    "profiles": "mapping",
    "rewrites": "path",
    "settings_review": "setting",
    "shell": "path",
    "site": "mapping",
    "standards": "setting",
    "theme": "mapping",
    "views": "mapping",
}
TOP_LEVEL_KEYS.update(
    {key: "text" for key in ("site_id", "tenant", "tenant_id", "workspace", "workspace_id")}
)

_NESTED_KINDS: dict[str, dict[str, str]] = {
    "site": {"home": "mapping", "navigation": "mapping"},
    "site.home": {
        "hero": "mapping",
        "visual": "mapping",
        "features": "list",
        "ideas": "mapping",
        "pipeline": "mapping",
        "deployments": "mapping",
        "sources": "mapping",
        "exports": "mapping",
        "quick_start": "mapping",
        "workflows": "mapping",
        "brand": "mapping",
        "stack": "mapping",
        "cta_links": "list",
        "metrics_head": "mapping",
        "explore": "mapping",
        "cta_band": "mapping",
    },
    "site.home.hero": {"ctas": "list"},
    "theme": {
        "effects": "mapping",
        "measure": "mapping",
        "fonts": "mapping",
        "overrides": "mapping",
    },
    "presentation": {"overrides": "list", "trusted_capabilities": "list"},
    "catalog": {"sections": "list"},
    "i18n": {"languages": "list"},
}

_TEXT_KEYS: dict[str, tuple[str, ...]] = {
    "theme": ("id", "use", "tokens", "styles", "templates"),
    "theme.overrides": ("tokens", "styles", "directives", "js", "fonts", "templates"),
    "presentation": ("layout", "skin", "variant"),
}

_KIND_NAMES = {
    "mapping": "a mapping",
    "list": "a list",
    "path": "a file path",
    "text": "text",
}


def describe(value: object) -> str:
    """Name a YAML value the way an operator would."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Mapping):
        return "a mapping"
    if isinstance(value, list | tuple):
        return "a list"
    if isinstance(value, str):
        return f"the text {value!r}" if value else "an empty string"
    if isinstance(value, int | float):
        return f"the number {value!r}"
    return f"a {type(value).__name__}"


@dataclass
class DocsYamlSource:
    """Line numbers for key paths in one ``docs.yaml`` file."""

    path: Path
    lines: dict[str, int] = field(default_factory=dict)

    def line(self, key_path: str) -> int | None:
        while key_path:
            if key_path in self.lines:
                return self.lines[key_path]
            head = key_path.rpartition(".")[0]
            if not head:
                head = key_path.rpartition("[")[0]
            if not head or head == key_path:
                return None
            key_path = head
        return None

    def message(
        self,
        key_path: str,
        problem: str,
        *,
        expected: str | None = None,
        found: str | None = None,
        line: int | None = None,
    ) -> str:
        where = str(self.path)
        if line is None and key_path:
            line = self.line(key_path)
        if line is not None:
            where = f"{where}:{line}"
        if key_path:
            where = f"{where}: {key_path}"
        message = f"{where}: {problem}"
        details = [
            part
            for part in (
                f"expected {expected}" if expected else None,
                f"found {found}" if found else None,
            )
            if part
        ]
        if details:
            message = f"{message} ({'; '.join(details)})"
        return message


def _record_lines(node: Node, key_path: str, lines: dict[str, int]) -> None:
    if isinstance(node, MappingNode):
        for key_node, value_node in node.value:
            if not isinstance(key_node, ScalarNode):
                continue
            child = f"{key_path}.{key_node.value}" if key_path else str(key_node.value)
            lines.setdefault(child, key_node.start_mark.line + 1)
            _record_lines(value_node, child, lines)
    elif isinstance(node, SequenceNode):
        for index, item in enumerate(node.value):
            _record_lines(item, f"{key_path}[{index}]", lines)


def _yaml_problem(exc: yaml.YAMLError) -> tuple[str, int | None]:
    problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
    context = getattr(exc, "context", None)
    if context:
        problem = f"{context}, {problem}"
    mark = getattr(exc, "problem_mark", None)
    return str(problem), (mark.line + 1 if mark is not None else None)


def read_docs_yaml(path: Path) -> tuple[Any, DocsYamlSource]:
    """Read and parse ``docs.yaml``, reporting read and syntax errors cleanly."""
    source = DocsYamlSource(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise CatalogConfigError(
            source.message("", "docs.yaml not found", expected="a docs.yaml file")
        ) from exc
    except OSError as exc:
        raise CatalogConfigError(
            source.message("", f"cannot read docs.yaml: {exc.strerror or exc}")
        ) from exc
    except UnicodeDecodeError as exc:
        raise CatalogConfigError(
            source.message("", "docs.yaml is not UTF-8 text", expected="UTF-8 text")
        ) from exc
    loader = yaml.SafeLoader(text)
    try:
        try:
            node = loader.get_single_node()
            if node is not None:
                _record_lines(node, "", source.lines)
            raw = loader.construct_document(node) if node is not None else None
        except yaml.YAMLError as exc:
            problem, line = _yaml_problem(exc)
            raise CatalogConfigError(
                source.message("", f"invalid YAML: {problem}", expected="valid YAML", line=line)
            ) from exc
    finally:
        loader.dispose()
    return raw, source


def _child(prefix: str, key: str) -> str:
    return f"{prefix}.{key}" if prefix else key


def _check_kind(source: DocsYamlSource, key_path: str, value: object, kind: str) -> None:
    if value is None:
        return
    ok = {
        "mapping": isinstance(value, Mapping),
        "list": isinstance(value, list),
        "path": isinstance(value, str),
        "text": isinstance(value, str),
    }[kind]
    if not ok:
        raise CatalogConfigError(
            source.message(
                key_path, "wrong type", expected=_KIND_NAMES[kind], found=describe(value)
            )
        )


def _walk_nested(source: DocsYamlSource, prefix: str, raw: Mapping[Any, Any]) -> None:
    for key, kind in _NESTED_KINDS.get(prefix, {}).items():
        if key in raw:
            _check_kind(source, _child(prefix, key), raw[key], kind)
    for key in _TEXT_KEYS.get(prefix, ()):
        value = raw.get(key)
        if value is not None and not isinstance(value, str):
            raise CatalogConfigError(
                source.message(
                    _child(prefix, key), "wrong type", expected="text", found=describe(value)
                )
            )
    for key, kind in _NESTED_KINDS.get(prefix, {}).items():
        value = raw.get(key)
        if kind == "mapping" and isinstance(value, Mapping):
            _walk_nested(source, _child(prefix, key), value)
    overrides = raw.get("overrides")
    if prefix == "theme" and isinstance(overrides, Mapping):
        _walk_nested(source, "theme.overrides", overrides)


def validate_docs_yaml(raw: Any, source: DocsYamlSource) -> dict[str, Any]:
    """Check the document shape and top-level keys; return the mapping."""
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise CatalogConfigError(
            source.message(
                "",
                "docs.yaml must be a mapping of settings",
                expected="a mapping",
                found=describe(raw),
            )
        )
    unknown = [key for key in raw if str(key) not in TOP_LEVEL_KEYS]
    if unknown:
        problems = []
        for key in unknown:
            name = str(key)
            close = difflib.get_close_matches(name, sorted(TOP_LEVEL_KEYS), n=1, cutoff=0.6)
            hint = f"; did you mean {close[0]!r}?" if close else ""
            problems.append(f"unknown top-level key {name!r}{hint}")
        raise CatalogConfigError(
            source.message(
                str(unknown[0]),
                "; ".join(problems),
                expected="one of " + ", ".join(sorted(TOP_LEVEL_KEYS)),
            )
        )
    for key, kind in TOP_LEVEL_KEYS.items():
        if key not in raw:
            continue
        if kind in {"mapping", "list"}:
            # mounts reports its own migration error for non-list values.
            if key != "mounts":
                _check_kind(source, key, raw[key], kind)
        elif kind in {"path", "text"} and raw[key] is not None and not isinstance(raw[key], str):
            raise CatalogConfigError(
                source.message(
                    key, "wrong type", expected=_KIND_NAMES[kind], found=describe(raw[key])
                )
            )
    for key, folder in (("brand", "brand"), ("standards", ".standards")):
        value = raw.get(key)
        if value is None or isinstance(value, bool):
            continue
        parts = Path(value).parts if isinstance(value, str) else ()
        if len(parts) != 2 or parts[0] != folder or not value.endswith(".yaml"):
            raise CatalogConfigError(
                source.message(
                    key,
                    "wrong value",
                    expected=f"true, false, or a YAML file inside {folder}/",
                    found=describe(value),
                )
            )
    for key in ("views", "overrides"):
        value = raw.get(key)
        if isinstance(value, Mapping):
            for name, target in value.items():
                if target is not None and not isinstance(target, str):
                    raise CatalogConfigError(
                        source.message(
                            f"{key}.{name}",
                            "wrong type",
                            expected="a template path",
                            found=describe(target),
                        )
                    )
    for key in ("site", "theme", "presentation", "catalog", "i18n"):
        value = raw.get(key)
        if isinstance(value, Mapping):
            _walk_nested(source, key, value)
    return dict(raw)
