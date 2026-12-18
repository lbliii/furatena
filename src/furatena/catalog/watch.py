"""Background source watcher — marks dirty paths without stat-scanning every request."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from contextvars import Context
from pathlib import Path

_ACTIVE_LIMIT = 32
_ACTIVE_TTL = 1.25  # Five author stream heartbeats.
_ACTIVE_INTERVAL = 0.06

_SKIP_DIRS = frozenset(
    {".git", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache", "frozen", ".docs-cache"}
)


class SourceWatcher:
    """Poll content roots for source file changes (no extra dependencies)."""

    def __init__(
        self,
        roots: tuple[Path, ...],
        *,
        interval: float = 1.0,
        extensions: frozenset[str] | None = None,
    ) -> None:
        self._roots = {root: root.resolve() for root in roots if root.is_dir()}
        self.roots = tuple(self._roots.values())
        self.interval = interval
        self.extensions = extensions or frozenset({".md"})
        self._dirty: set[Path] = set()
        self._lock = threading.Lock()
        self._wake = threading.Condition(self._lock)
        self._active: dict[Path, float] = {}
        self._aliases: dict[Path, Path] = {}
        self._tracked: set[Path] = set()
        # Only the watcher thread touches timestamps after construction.
        self._mtimes: dict[Path, float] = {}
        self._dir_mtimes: dict[Path, float] = {}
        self._revision = 0
        self._listeners: dict[asyncio.Event, asyncio.AbstractEventLoop] = {}
        self._stopped = False
        self._thread: threading.Thread | None = None
        self._rescan(initial=True)

    def start(self) -> None:
        if self._thread is not None or not self.roots:
            return
        self._thread = threading.Thread(target=self._loop, name="fura-watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        with self._wake:
            self._stopped = True
            self._wake.notify()

    def _prioritize(self, root: Path, source: str) -> None:
        """Renew interest without doing filesystem work on a request thread."""
        canonical = self._roots.get(root)
        if canonical is None or self.interval <= _ACTIVE_INTERVAL:
            return
        path = canonical / source
        with self._wake:
            path = self._aliases.get(path, path)
            if self._stopped or path not in self._tracked:
                return
            if len(self._active) >= _ACTIVE_LIMIT and path not in self._active:
                return
            if not self._active:
                self._wake.notify()
            self._active[path] = time.monotonic() + _ACTIVE_TTL

    def note_dirty(self, path: Path) -> None:
        path = path.resolve()
        with self._lock:
            self._dirty.add(path)
            self._signal_locked()

    def drain_dirty(self) -> set[Path]:
        with self._lock:
            dirty = set(self._dirty)
            self._dirty.clear()
            return dirty

    def _change_token(self) -> int:
        with self._lock:
            return self._revision

    async def _wait_for_change(self, token: int) -> None:
        """Wake on a hint or the normal replay check, even if another client drained the paths."""
        event = asyncio.Event()
        with self._lock:
            if token != self._revision:
                return
            self._listeners[event] = asyncio.get_running_loop()
        try:
            await asyncio.wait_for(event.wait(), timeout=0.25)
        except TimeoutError:
            # Changes published outside this watcher still need periodic replay.
            return
        finally:
            with self._lock:
                self._listeners.pop(event, None)

    def _signal_locked(self) -> None:
        # Only the owning loop touches its event. Never forward a path or request context.
        self._revision += 1
        listeners, self._listeners = self._listeners, {}
        for event, loop in listeners.items():
            try:
                loop.call_soon_threadsafe(event.set, context=Context())
            except RuntimeError:
                if not loop.is_closed():
                    raise

    def _loop(self) -> None:
        tick = 0
        sweep = time.monotonic() + self.interval
        check = 0.0
        pending: dict[Path, tuple[float, int]] = {}
        while True:
            with self._wake:
                if self._stopped:
                    return
                now = time.monotonic()
                for path in tuple(self._active):
                    if self._active[path] <= now:
                        del self._active[path]
                deadline = min(sweep, check) if self._active else sweep
                if now < deadline:
                    self._wake.wait(deadline - now)
                    continue
                active = tuple(self._active)

            # Renewals and fast checks never advance or postpone the rescan counter.
            if now >= sweep:
                tick += 1
                if tick % 30 == 0:
                    self._rescan(active=active)
                else:
                    self._poll_tracked(active)
                # A normal sweep cannot publish half of an active editor's write.
                pending = {p: stamp for p, stamp in pending.items() if p in active}
                sweep = time.monotonic() + self.interval
            else:
                pending = self._poll_active(active, pending)
            with self._lock:
                if self._dirty:
                    self._signal_locked()
            check = time.monotonic() + _ACTIVE_INTERVAL

    def _poll_active(
        self, paths: tuple[Path, ...], pending: dict[Path, tuple[float, int]]
    ) -> dict[Path, tuple[float, int]]:
        """Require two matching observations before accelerating an in-place write."""
        changed = {}
        for path in paths:
            try:
                stat = path.stat()
            except OSError:
                # The regular sweep handles removals and transient rename gaps.
                continue
            if self._mtimes.get(path) == stat.st_mtime:
                continue
            stamp = (stat.st_mtime, stat.st_size)
            if pending.get(path) != stamp:
                changed[path] = stamp
                continue
            self._mtimes[path] = stat.st_mtime
            with self._lock:
                self._dirty.add(path)
        return changed

    def _walk_dir(self, base: Path) -> tuple[dict[Path, float], set[Path], dict[Path, Path]]:
        dir_mtimes: dict[Path, float] = {}
        files: set[Path] = set()
        aliases: dict[Path, Path] = {}
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
            dpath = Path(dirpath)
            try:
                dir_mtimes[dpath] = dpath.stat().st_mtime
            except OSError:
                continue
            for name in filenames:
                path = dpath / name
                if path.suffix.lower() not in self.extensions:
                    continue
                resolved = path.resolve()
                files.add(resolved)
                if resolved != path:
                    aliases[path] = resolved
        return dir_mtimes, files, aliases

    def _rescan(self, *, initial: bool = False, active: tuple[Path, ...] = ()) -> None:
        current: set[Path] = set()
        aliases: dict[Path, Path] = {}
        dir_mtimes: dict[Path, float] = {}
        for root in self.roots:
            sub_dirs, sub_files, sub_aliases = self._walk_dir(root)
            dir_mtimes.update(sub_dirs)
            current.update(sub_files)
            aliases.update(sub_aliases)
        self._dir_mtimes = dir_mtimes
        removed = self._tracked - current
        with self._lock:
            self._dirty |= removed
            if not initial:
                self._dirty.update(current - self._tracked)
            for path in removed:
                self._mtimes.pop(path, None)
                self._active.pop(path, None)
            self._tracked = current
            self._aliases = aliases
        for path in current:
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            prev = self._mtimes.get(path)
            if prev is None:
                self._mtimes[path] = mtime
            elif mtime != prev and path not in active:
                self._mtimes[path] = mtime
                with self._lock:
                    self._dirty.add(path)

    def _reconcile_changed_dirs(
        self,
        changed_dirs: list[Path],
        removed_dirs: list[Path],
        *,
        active: tuple[Path, ...] = (),
    ) -> None:
        for removed_dir in removed_dirs:
            self._dir_mtimes.pop(removed_dir, None)
            gone = {p for p in self._tracked if p.is_relative_to(removed_dir)}
            if gone:
                with self._lock:
                    self._dirty |= gone
                    self._tracked -= gone
                    for p in gone:
                        self._mtimes.pop(p, None)
                        self._active.pop(p, None)
        for changed_dir in changed_dirs:
            sub_dirs, sub_files, sub_aliases = self._walk_dir(changed_dir)
            self._dir_mtimes.update(sub_dirs)
            # Prune any tracked subdirectories under changed_dir that disappeared.
            for existing_dir in tuple(self._dir_mtimes):
                if existing_dir.is_relative_to(changed_dir) and existing_dir not in sub_dirs:
                    self._dir_mtimes.pop(existing_dir, None)
            previously_tracked = {p for p in self._tracked if p.is_relative_to(changed_dir)}
            added = sub_files - previously_tracked
            removed = previously_tracked - sub_files
            if added or removed or sub_aliases:
                with self._lock:
                    self._dirty |= added | removed
                    self._tracked |= added
                    self._tracked -= removed
                    self._aliases.update(sub_aliases)
                    for p in removed:
                        self._mtimes.pop(p, None)
                        self._active.pop(p, None)
            for p in added:
                try:
                    self._mtimes[p] = p.stat().st_mtime
                except OSError:
                    continue

    def _poll_tracked(self, active: tuple[Path, ...] = ()) -> None:
        changed_dirs: list[Path] = []
        removed_dirs: list[Path] = []
        for dpath, prev_mtime in tuple(self._dir_mtimes.items()):
            try:
                mtime = dpath.stat().st_mtime
            except OSError:
                removed_dirs.append(dpath)
                continue
            if mtime != prev_mtime:
                changed_dirs.append(dpath)
        if changed_dirs or removed_dirs:
            self._reconcile_changed_dirs(changed_dirs, removed_dirs, active=active)

        for path in tuple(self._tracked):
            try:
                mtime = path.stat().st_mtime
            except OSError:
                with self._lock:
                    self._dirty.add(path)
                continue
            prev = self._mtimes.get(path)
            if prev is not None and mtime != prev and path not in active:
                self._mtimes[path] = mtime
                with self._lock:
                    self._dirty.add(path)
