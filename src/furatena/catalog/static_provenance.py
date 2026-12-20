"""Portable input fingerprints for fresh local static builds.

Never use the published manifest as a source of filesystem paths. Resolve
inputs from the operator's trusted application and publish only digests.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata, util
from itertools import batched
from pathlib import Path

from furatena.catalog.autodoc import autodoc_input_paths
from furatena.catalog.config import load_docs_config
from furatena.catalog.inventories import load_inventories_config
from furatena.catalog.workers import resolve_workers

_IGNORE = {".git", ".venv", ".docs-cache", "__pycache__", ".pytest_cache", ".ruff_cache"}


def _digest(value: object) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(data).hexdigest()


def file_digest(path: Path) -> str:
    """SHA-256 of one file without a large scratch allocation for small pages."""
    with path.open("rb") as stream:
        block = stream.read(65536)
        digest = hashlib.sha256(block)
        if len(block) == 65536:
            hashlib.file_digest(stream, lambda: digest)
        return digest.hexdigest()


def file_digests(paths: set[Path], *, workers: int) -> dict[Path, str]:
    """Verify every byte in bounded batches of caller-discovered paths."""

    def read_batch(batch: tuple[Path, ...]) -> dict[Path, str]:
        return {path: file_digest(path) for path in batch}

    workers = min(8, workers)
    if workers <= 1 or len(paths) < 256:
        return read_batch(tuple(paths))
    hashes = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for completed in pool.map(
            read_batch, batched(paths, 32, strict=False), buffersize=workers * 2
        ):
            hashes.update(completed)
    return hashes


def _tree(root: Path | None, *, snapshot: dict[str, str] | None = None) -> str:
    if root is None or not root.exists():
        return "missing"
    if root.is_file():
        return file_digest(root)
    paths = set()
    for folder, dirs, files in root.walk():
        dirs[:] = [name for name in dirs if name not in _IGNORE]
        for name in files:
            path = folder / name
            if name != ".DS_Store" and path.is_file():
                paths.add(path)
    hashes = file_digests(paths, workers=resolve_workers())
    records = {path.relative_to(root).as_posix(): digest for path, digest in hashes.items()}
    if snapshot is not None:
        snapshot.update(records)
    return _digest(records)


def _dependencies(root: Path, project: Path) -> str:
    versions = {}
    for name in (
        "bengal-chirp",
        "bengal-pounce",
        "kida-templates",
        "patitas",
        "pyyaml",
        "rosettes",
    ):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = "uninstalled"
    # Editable installs can change without a version bump.
    packages = {}
    for name in ("furatena", "patitas", "chirp", "kida", "rosettes", "pounce"):
        spec = util.find_spec(name)
        if spec and spec.origin and spec.submodule_search_locations:
            packages[name] = _tree(Path(spec.origin).parent)
    locks = [
        _tree(folder / name)
        for folder in (root, project)
        for name in ("pyproject.toml", "uv.lock", "requirements.txt", "poetry.lock", "pdm.lock")
    ]
    return _digest([sys.implementation.cache_tag, sys.version_info[:3], versions, packages, locks])


def static_build_inputs(
    app_root: Path,
    *,
    base_path: str,
    site_url: str,
    include_index_txt: bool = True,
    release_feed: bool = False,
    source: Path | None = None,
    mount: str | None = None,
    _local_files: dict[str, str] | None = None,
) -> dict[str, str] | None:
    """Recompute a local build identity. Remote source providers require a separate contract."""
    root = app_root.resolve()
    repo = root.parent if root.name == "app" else root
    project = root.parent if root.name in {"app", "site"} else root
    docs = root / "docs.yaml"
    config = load_docs_config(docs)
    mounts = config.mounts
    if any(item.source.provider != "filesystem" for item in mounts):
        return None
    sources = {item.id: _tree(item.content_root, snapshot=_local_files) for item in mounts}
    if source is not None and (
        not source.is_dir() or not mount or sources.get(mount) != _tree(source)
    ):
        raise ValueError("source does not match the selected application mount.")
    autodoc = repo / "config/autodoc.yaml"
    api = [_tree(path) for path in autodoc_input_paths(autodoc, repo_root=repo)]
    configuration = [
        docs,
        config.rewrites_path,
        config.inventories_path,
        config.locales_dir,
        config.theme_dir,
        config.templates_dir,
        autodoc,
        root / "assets",
        root / "data",
        repo / "data",
        *(item.data for _, item in sorted(config.compose.items())),
    ]
    specs, _ = load_inventories_config(config.inventories_path)
    caches = [root / item.cache for item in specs if item.cache]
    result = {
        "schema": "furatena.static-inputs.v1",
        "sources": _digest([sources if _local_files is None else {}, api]),
        "configuration": _digest([_tree(path) for path in configuration]),
        "dependencies": _dependencies(root, project),
        "options": _digest(
            [
                base_path.rstrip("/"),
                site_url.rstrip("/"),
                include_index_txt,
                os.environ.get("SOURCE_DATE_EPOCH"),
                *(["release-feed"] if release_feed else []),
            ]
        ),
    }
    # The initial freeze can populate an empty inventory cache.
    if all(path.is_file() for path in caches):
        result["inventories"] = _digest([_tree(path) for path in caches])
    return result


def local_catalog_identity(root: Path) -> str | None:
    """Identify self-contained local inputs. External and managed sources use live sync."""
    snapshot = _local_snapshot(root)
    return _digest(snapshot) if snapshot is not None else None


def _local_snapshot(root: Path) -> dict[str, str] | None:
    """Identify self-contained local inputs. External and managed sources use live sync."""
    from furatena.catalog.identity import is_default_identity
    from furatena.catalog.presentation_pack import resolve_presentation
    from furatena.catalog.seo import docs_base_url

    config = load_docs_config(root / "docs.yaml")
    if (
        len(config.mounts) != 1
        or config.mounts[0].source.provider != "filesystem"
        or config.mounts[0].editions is not None
        or not config.mounts[0].content_root.resolve().is_relative_to(root)
        or not is_default_identity(config.identity.to_meta())
        or config.inventories_path
        or config.brand
        or config.presentation.skin not in (None, "vanilla")
        or config.presentation.layout not in (None, "docs")
        or config.presentation.overrides
        or config.compose
    ):
        return None
    files: dict[str, str] = {}
    inputs = static_build_inputs(
        root,
        base_path=os.environ.get("FURA_BASE_PATH", ""),
        site_url=docs_base_url(),
        _local_files=files,
    )
    if inputs is None:
        return None
    files[""] = _digest(
        [
            "local-catalog-v3",
            resolve_presentation(config).record.content_digest,
            str(root),
            inputs,
            _tree(config.standards_path),
            {key: value for key, value in os.environ.items() if key.startswith("FURA_")},
        ]
    )
    return files


def _snapshot_identity(files: dict[str, str]) -> str:
    return _digest(files)


def _changed_source(
    previous: Path, current: dict[str, str], receipt: bytes, frozen_digest: str
) -> tuple[str, str] | None:
    """Only return a name independently discovered in the current input walk."""
    if not previous.is_file() or not receipt:
        return None
    try:
        old = json.loads(previous.read_bytes())
    except ValueError, OSError:
        return None
    if not isinstance(old, dict) or old.keys() != current.keys() or old.get("") != current[""]:
        return None
    changed = [name for name in current if current[name] != old[name]]
    if len(changed) != 1 or not changed[0].endswith(".md"):
        return None
    if _receipt_for_tree(_digest(old), frozen_digest).encode() != receipt:
        return None
    return changed[0], old[changed[0]]


def local_catalog_receipt(identity: str, frozen: Path) -> str:
    """Private digest of both sides of the cache. Never trust a published path list."""
    return _receipt_for_tree(identity, _tree(frozen))


def _receipt_for_tree(identity: str, frozen_digest: str) -> str:
    return _digest([identity, frozen_digest])
