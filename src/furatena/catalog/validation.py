"""Generation-scoped docs validation snapshots."""

from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any

from furatena.catalog.check import check_catalog_configuration, check_catalog_content
from furatena.catalog.incremental_check import IncrementalContentValidator

_DEFAULT_CHECK_CATALOG_CONTENT = check_catalog_content

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ValidationSnapshot:
    """Immutable validation result for one catalog/configuration generation."""

    catalog_generation: int
    configuration_fingerprint: str
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.errors


class ValidationSnapshotService:
    """Publish one thread-safe validation result per effective generation."""

    def __init__(
        self,
        catalog: Any,
        *,
        views: Any = None,
        docs: Any = None,
        theme: Any = None,
        template_env: Callable[[], Any | None] | None = None,
    ) -> None:
        self.catalog = catalog
        self.views = views
        self.docs = docs
        self.theme = theme
        self._template_env = template_env or (lambda: None)
        self._lock = RLock()
        self._state_lock = threading.Lock()
        self._content_results: dict[int, tuple[tuple[str, ...], tuple[str, ...]]] = {}
        self._configuration_results: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}
        self._snapshots: dict[tuple[int, str], ValidationSnapshot] = {}
        self._latest: ValidationSnapshot | None = None
        self._revision = 0
        self._last_error: str | None = None
        self._listeners: list[Callable[[ValidationSnapshot], None]] = []
        self._bg_lock = threading.Lock()
        self._bg_cond = threading.Condition(self._bg_lock)
        self._bg_pending = False
        self._bg_stopped = False
        self._bg_thread: threading.Thread | None = None
        self._incremental = IncrementalContentValidator()

    @property
    def revision(self) -> int:
        with self._state_lock:
            return self._revision

    @property
    def latest_catalog_generation(self) -> int | None:
        with self._state_lock:
            return self._latest.catalog_generation if self._latest is not None else None

    @property
    def last_error(self) -> str | None:
        with self._state_lock:
            return self._last_error

    def add_listener(self, callback: Callable[[ValidationSnapshot], None]) -> None:
        """Register a callback invoked whenever a fresh snapshot is published."""
        with self._state_lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def schedule_refresh(self) -> None:
        """Coalesce and schedule a single-flight background validation pass."""
        with self._bg_cond:
            if self._bg_stopped:
                return
            self._bg_pending = True
            if self._bg_thread is None or not self._bg_thread.is_alive():
                self._bg_thread = threading.Thread(
                    target=self._background_loop,
                    name="fura-validate",
                    daemon=True,
                )
                self._bg_thread.start()
            self._bg_cond.notify()

    def stop(self) -> None:
        """Stop the background validation worker if running."""
        with self._bg_cond:
            self._bg_stopped = True
            self._bg_pending = False
            self._bg_cond.notify_all()

    def _background_loop(self) -> None:
        while True:
            with self._bg_cond:
                while not self._bg_pending and not self._bg_stopped:
                    self._bg_cond.wait()
                if self._bg_stopped:
                    return
                self._bg_pending = False
            try:
                self.snapshot()
            except Exception as exc:
                _LOG.warning("Background validation failed: %s", exc, exc_info=True)
                with self._state_lock:
                    self._last_error = str(exc)

    def snapshot_nonblocking(
        self,
        *,
        trigger_refresh: bool = True,
    ) -> tuple[ValidationSnapshot | None, bool]:
        """Return (latest_snapshot, is_stale) immediately without blocking on checks."""
        generation = int(self.catalog.generation)
        fingerprint = self.configuration_fingerprint()
        with self._state_lock:
            latest = self._latest
        if (
            latest is not None
            and latest.catalog_generation == generation
            and latest.configuration_fingerprint == fingerprint
        ):
            return latest, False
        if trigger_refresh:
            self.schedule_refresh()
        return latest, True

    def snapshot(self, *, force: bool = False) -> ValidationSnapshot:
        """Return the current snapshot, recomputing once after invalidation."""
        published: ValidationSnapshot | None = None
        listeners: tuple[Callable[[ValidationSnapshot], None], ...] = ()
        with self._lock:
            while True:
                generation = int(self.catalog.generation)
                fingerprint = self.configuration_fingerprint()
                key = (generation, fingerprint)
                cached = self._snapshots.get(key)
                if cached is not None and not force:
                    return cached
                snapshot = self._compute_snapshot(
                    generation,
                    fingerprint,
                    force=force,
                )
                if (
                    generation == int(self.catalog.generation)
                    and fingerprint == self.configuration_fingerprint()
                ):
                    self._content_results = {generation: self._content_results[generation]}
                    self._configuration_results = {
                        fingerprint: self._configuration_results[fingerprint]
                    }
                    self._snapshots = {key: snapshot}
                    with self._state_lock:
                        self._latest = snapshot
                        self._revision += 1
                        self._last_error = None
                        listeners = tuple(self._listeners)
                    published = snapshot
                    break
                force = False
        assert published is not None
        for callback in listeners:
            try:
                callback(published)
            except Exception:
                _LOG.debug("Validation listener failed", exc_info=True)
        return published

    def _compute_snapshot(
        self,
        generation: int,
        fingerprint: str,
        *,
        force: bool,
    ) -> ValidationSnapshot:
        if force or generation not in self._content_results:
            if (
                check_catalog_content is _DEFAULT_CHECK_CATALOG_CONTENT
                and hasattr(self.catalog, "nodes")
            ):
                errors, warnings = self._incremental.validate(
                    self.catalog,
                    views=self.views,
                    docs=self.docs,
                    inventory_store=self.catalog.inventory_store,
                    force=force,
                )
            else:
                errors, warnings = check_catalog_content(
                    self.catalog,
                    views=self.views,
                    docs=self.docs,
                    inventory_store=self.catalog.inventory_store,
                )
            self._content_results[generation] = (tuple(errors), tuple(warnings))
        if force or fingerprint not in self._configuration_results:
            errors, warnings = check_catalog_configuration(
                self.catalog,
                views=self.views,
                docs=self.docs,
                theme=self.theme,
                template_env=self._template_env(),
            )
            self._configuration_results[fingerprint] = (tuple(errors), tuple(warnings))
        content_errors, content_warnings = self._content_results[generation]
        config_errors, config_warnings = self._configuration_results[fingerprint]
        return ValidationSnapshot(
            catalog_generation=generation,
            configuration_fingerprint=fingerprint,
            errors=tuple(sorted((*content_errors, *config_errors))),
            warnings=tuple(sorted((*content_warnings, *config_warnings))),
        )

    def configuration_fingerprint(self) -> str:
        """Fingerprint docs/theme/template inputs without reading file contents."""
        digest = hashlib.sha256(repr(self.docs).encode("utf-8"))
        for path in self._configuration_paths():
            try:
                stat = path.stat()
            except OSError:
                digest.update(f"missing:{path}".encode())
                continue
            digest.update(str(path).encode("utf-8"))
            digest.update(f":{stat.st_mtime_ns}:{stat.st_size}".encode("ascii"))
        return f"sha256:{digest.hexdigest()}"

    def _configuration_paths(self) -> tuple[Path, ...]:
        if self.docs is None:
            return ()
        files = {
            self.docs.root / "docs.yaml",
            self.docs.mounts_path,
            self.docs.rewrites_path,
            self.docs.inventories_path,
        }
        roots = {
            self.docs.templates_dir,
            self.docs.framework_templates_dir,
            self.docs.theme_dir,
            *(getattr(self.theme, "template_roots", ()) or ()),
        }
        paths = {Path(path).resolve() for path in files if path is not None}
        for root in roots:
            root = Path(root).resolve()
            if root.is_dir():
                paths.update(path.resolve() for path in root.rglob("*") if path.is_file())
            else:
                paths.add(root)
        return tuple(sorted(paths, key=str))
