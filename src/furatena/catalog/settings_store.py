"""Strict YAML and compare-and-swap storage shared by site settings."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, cast

import yaml

from furatena.catalog.author_store import (
    AuthorSourceConflict,
    FilesystemAuthorMutationStore,
    source_revision,
)

_LIMIT = 4_000_000
_KEY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}")


def key(value: object, field: str) -> str:
    if not isinstance(value, str) or not _KEY.fullmatch(value):
        raise ValueError(
            f"Use a simple identifier for {field} (letters, digits, dots, hyphens or underscores)."
        )
    return value


def mapping(value: object, field: str, allowed: str = "") -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise ValueError(f"Provide a mapping with named fields for {field}.")
    if allowed and (extra := value.keys() - set(allowed.split())):
        raise ValueError(f"Remove the unknown field {field}.{min(extra)} from the settings file.")
    return cast(dict[str, Any], value)


def label(value: object, field: str) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 120
        or not value.isprintable()
    ):
        raise ValueError(f"Provide a single line for {field} of 1-120 characters.")
    return value.strip()


def settings_path(root: Path, value: object, kind: str) -> Path | None:
    if value is None or value is False:
        return None
    folder = ".standards" if kind == "standards" else "brand"
    if value is True:
        value = ".standards/library.yaml" if kind == "standards" else "brand/brand.yaml"
    if (
        not isinstance(value, str)
        or len(Path(value).parts) != 2
        or Path(value).parts[0] != folder
        or not value.endswith(".yaml")
    ):
        raise ValueError(f"Set {kind} to a YAML file inside {folder}/.")
    path = root / folder / key(Path(value).name, kind)
    check_path(path)
    return path


def check_path(path: Path) -> None:
    if path.is_symlink() or path.parent.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("Use an ordinary settings file and directory without symbolic links.")


class _Loader(yaml.SafeLoader):
    depth = 0

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent) or self.depth >= 20:
            raise ValueError("Use plain YAML values without aliases or deep nesting.")
        self.depth += 1
        try:
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node, deep=False):
        result = {}
        for k, v in node.value:
            name = self.construct_object(k, deep=deep)
            if not isinstance(name, str) or name in result:
                raise ValueError(
                    f"Use unique string keys in settings at line {k.start_mark.line + 1}."
                )
            result[name] = self.construct_object(v, deep=deep)
        return result


def parse_settings(text: str) -> dict[str, Any]:
    if len(text.encode()) > _LIMIT:
        raise ValueError("Reduce the settings document to 4 MB or less.")
    try:
        raw = yaml.load(text, Loader=_Loader)
        json.dumps(raw, allow_nan=False)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark else ""
        raise ValueError(f"Correct the settings YAML{where} and submit the file again.") from exc
    except (TypeError, OverflowError) as exc:
        raise ValueError("Use plain strings, numbers, lists and mappings in settings.") from exc
    obj = mapping(raw, "settings")
    if type(obj.get("version")) is not int or obj["version"] != 1:
        raise ValueError("Set version to 1 in the settings document.")
    return obj


def read_source(path: Path) -> str:
    check_path(path)
    if path.stat().st_size > _LIMIT:
        raise ValueError("Reduce the settings document to 4 MB or less.")
    return path.read_text(encoding="utf-8")


def save_source(path: Path, text: str, revision: str, *, actor: str) -> str:
    """Keep old source for restore. One immutable history record per proposed transition."""
    check_path(path)
    store = FilesystemAuthorMutationStore()
    before = read_source(path) if path.exists() else ""
    if (source_revision(before) if path.exists() else "") != revision:
        raise ValueError("Settings changed. Reload the current version before saving.")
    digest = hashlib.sha256(text.encode()).hexdigest()
    record = json.dumps(
        dict(previous=revision, source=before, actor=actor, result=digest), sort_keys=True
    )
    history = path.parent / ".history" / path.name
    if history.parent.is_symlink() or history.is_symlink():
        raise ValueError("Use a local history directory without symbolic links.")
    archive = history / (hashlib.sha256(record.encode()).hexdigest() + ".json")
    try:
        if not archive.exists():
            store.create(archive, record)
        if revision:
            return store.replace(path, text, expected_revision=revision).revision
        return store.create(path, text).revision
    except AuthorSourceConflict as exc:
        raise ValueError("Settings changed. Reload the current version before saving.") from exc
