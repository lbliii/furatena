"""Fast preview checks must preserve the ordinary watcher's coverage and ownership."""

import asyncio
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from furatena.catalog.access import AccessSubject
from furatena.catalog.author_benchmarks import _write_author_config, generate_author_corpus
from furatena.catalog.docs_app import DocsApp
from furatena.catalog.runtime import ServeConfig, ServeMode
from furatena.catalog.watch import _ACTIVE_LIMIT, SourceWatcher


def _edit(path: Path, text: str) -> None:
    previous = path.stat().st_mtime
    path.write_text(text)
    os.utime(path, (previous + 1, previous + 1))


def test_open_file_wakes_idle_watcher_and_expires(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("furatena.catalog.watch._ACTIVE_TTL", 0.5)
    page = tmp_path / "page.md"
    page.write_text("red()")
    alias = tmp_path / "linked.md"
    alias.symlink_to(page)
    watcher = SourceWatcher((tmp_path,), interval=30)
    watcher.start()
    try:
        _edit(page, "tan()")
        watcher._prioritize(tmp_path, alias.name)
        deadline = time.monotonic() + 3
        while not (dirty := watcher.drain_dirty()):
            assert time.monotonic() < deadline, "active source did not wake the idle watcher"
            time.sleep(0.01)
        assert dirty == {page.resolve()}
        while True:
            with watcher._lock:
                if not watcher._active:
                    break
            assert time.monotonic() < deadline, "closed preview retained watcher interest"
            time.sleep(0.01)
        assert watcher.drain_dirty() == set()
    finally:
        watcher.stop()
        assert watcher._thread
        watcher._thread.join(timeout=1)
        assert not watcher._thread.is_alive()


def test_burst_requires_stability_and_regular_scan_does_not_repeat_it(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text("original")
    watcher = SourceWatcher((tmp_path,))
    paths = (page.resolve(),)
    _edit(page, "partial")
    pending = watcher._poll_active(paths, {})
    assert not watcher.drain_dirty()
    watcher._poll_tracked(paths)
    watcher._rescan(active=paths)
    assert not watcher.drain_dirty()
    _edit(page, "finished")
    replacement = tmp_path / "temporary"
    replacement.write_text("final")
    stamp = page.stat().st_mtime + 1
    os.utime(replacement, (stamp, stamp))
    os.replace(replacement, page)
    pending = watcher._poll_active(paths, pending)
    assert not watcher.drain_dirty()
    assert watcher._poll_active(paths, pending) == {}
    assert watcher.drain_dirty() == set(paths)
    watcher._poll_tracked()
    assert not watcher.drain_dirty()
    page.unlink()
    assert watcher._poll_active(paths, {}) == {}
    watcher._poll_tracked()
    assert watcher.drain_dirty() == set(paths)


def test_interest_is_bounded_and_sweeps_reconcile_overflow_and_new_files(tmp_path: Path) -> None:
    paths = [tmp_path / f"page-{i}.md" for i in range(_ACTIVE_LIMIT + 8)]
    for path in paths:
        path.write_text("original")
    watcher = SourceWatcher((tmp_path,))
    watcher._prioritize(tmp_path, "untracked.md")
    assert not watcher._active
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda path: watcher._prioritize(tmp_path, path.name), paths * 3))
    assert len(watcher._active) == _ACTIVE_LIMIT
    active = next(iter(watcher._active))
    other = next(p for p in paths if p.resolve() not in watcher._active)
    _edit(other, "overflow")
    watcher._poll_tracked()
    assert watcher.drain_dirty() == {other.resolve()}
    active.unlink()
    new = tmp_path / "new.md"
    new.write_text("new")
    watcher._rescan()
    assert watcher.drain_dirty() == {active, new.resolve()}
    assert active not in watcher._active


def test_only_authorized_watch_renews_interest(tmp_path: Path) -> None:
    root = generate_author_corpus(tmp_path, page_count=3)
    config = _write_author_config(tmp_path / "app", root)
    with patch.object(SourceWatcher, "start"):
        docs = DocsApp.from_paths(
            config,
            repo_root=tmp_path,
            autodoc=False,
            serve=ServeConfig(ServeMode.AUTHOR, None, False, True),
        )
    watcher = docs.catalog._watcher
    assert watcher is not None
    subject = AccessSubject.anonymous()
    slug = "docs/page-00001"
    docs._author_invalidation_payload(slug)
    docs._author_invalidation_payload("missing", replay_for=subject)
    with patch.object(docs.catalog, "can_access_node", return_value=False):
        denied = docs._author_invalidation_payload(slug, replay_for=subject)
    assert denied["generation"] == "unavailable"
    assert not watcher._active
    docs._author_invalidation_payload(slug, replay_for=subject)
    assert set(watcher._active) == {(root / f"{slug}.md").resolve()}


def test_thread_signal_wakes_each_stream_and_cleans_up_cancellation(tmp_path: Path) -> None:
    watcher = SourceWatcher((tmp_path,))

    async def exercise() -> None:
        token = watcher._change_token()
        first, second, cancelled = [
            asyncio.create_task(watcher._wait_for_change(token)) for _ in range(3)
        ]
        await asyncio.sleep(0)
        assert len(watcher._listeners) == 3
        cancelled.cancel()
        await asyncio.gather(cancelled, return_exceptions=True)
        assert len(watcher._listeners) == 2
        await asyncio.to_thread(watcher.note_dirty, tmp_path / "page.md")
        assert watcher.drain_dirty()
        assert not watcher._listeners
        await asyncio.gather(first, second)
        # An edit between checking the payload and registering must not be lost.
        late = asyncio.create_task(watcher._wait_for_change(token))
        await asyncio.sleep(0)
        assert late.done()
        await late
        await watcher._wait_for_change(watcher._change_token())
        assert not watcher._listeners

    asyncio.run(exercise())
