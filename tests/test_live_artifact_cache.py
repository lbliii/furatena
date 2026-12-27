"""Bounds and publication races for public HTTP representations."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

from furatena.catalog.access import AccessSubject
from furatena.catalog.conditional_response import LiveArtifactCache
from furatena.catalog.registry import CatalogRegistry, MountConfig


@pytest.fixture
def catalog(tmp_path: Path) -> CatalogRegistry:
    content = tmp_path / "content"
    content.mkdir()
    (content / "page.md").write_text("# Old\n")
    return CatalogRegistry(
        (MountConfig("docs", "Docs", content, default=True),),
        repo_root=tmp_path,
        app_root=tmp_path,
        autodoc=False,
        workers=1,
    )


def test_admission_and_eviction(catalog: CatalogRegistry, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = LiveArtifactCache(catalog, max_bytes=4)
    subject = AccessSubject.anonymous()

    def read(name: str, value: str) -> str:
        return cache.response(name, subject, lambda: value).text

    assert read("a", "é") == "é"
    assert read("b", "bb") == "bb"
    assert read("a", "x") == "é"
    assert read("c", "c") == "c"
    assert read("a", "x") == "é"
    assert read("b", "y") == "y"
    assert read("big", "12345") == "12345"
    assert read("big", "1") == "1"
    with catalog.use_edition("legacy"):
        assert read("big", "2") == "2"
    assert read("big", "3") == "1"
    monkeypatch.setattr(catalog, "remote_shards", object())
    assert read("big", "4") == "4"
    assert read("big", "5") == "5"


def test_late_render_cannot_replace_new_generation(catalog: CatalogRegistry) -> None:
    cache = LiveArtifactCache(catalog)
    subject = AccessSubject.anonymous()
    started = Event()
    finish = Event()

    def slow() -> str:
        started.set()
        assert finish.wait(10)
        return "old"

    with ThreadPoolExecutor(max_workers=1) as executor:
        old = executor.submit(cache.response, "page", subject, slow)
        try:
            assert started.wait(10)
            page = catalog.default_mount.content_root / "page.md"
            page.write_text("# New\n")
            assert catalog.apply_source_changes({page})
            assert cache.response("page", subject, lambda: "new").text == "new"
        finally:
            finish.set()
        assert old.result().text == "old"
    assert cache.response("page", subject, lambda: "unexpected").text == "new"


def test_render_failure_allows_retry(catalog: CatalogRegistry) -> None:
    cache = LiveArtifactCache(catalog)
    subject = AccessSubject.anonymous()

    def fail() -> str:
        raise ValueError("invalid")

    with pytest.raises(ValueError, match="invalid"):
        cache.response("page", subject, fail)
    assert cache.response("page", subject, lambda: "ok").text == "ok"


def test_simultaneous_misses_share_one_render(
    catalog: CatalogRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    from concurrent.futures import Future

    from furatena.catalog import conditional_response

    cache = LiveArtifactCache(catalog)
    subject = AccessSubject.anonymous()
    started = Event()
    joined = Event()

    class ObservedFuture(Future):
        def result(self, timeout=None):
            joined.set()
            return super().result(timeout=timeout)

    monkeypatch.setattr(conditional_response, "Future", ObservedFuture)

    def render() -> str:
        started.set()
        assert joined.wait(10)
        return "shared"

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(cache.response, "page", subject, render)
        assert started.wait(10)
        second = executor.submit(cache.response, "page", subject, lambda: "duplicate")
        assert first.result().text == second.result().text == "shared"


def test_cache_bounds_small_entries_and_oversized_keys(catalog: CatalogRegistry) -> None:
    cache = LiveArtifactCache(catalog)
    subject = AccessSubject.anonymous()
    for index in range(129):
        cache.response("page", subject, lambda: "first", vary=(str(index),))
    assert cache.response("page", subject, lambda: "miss", vary=("0",)).text == "miss"
    for value in ("one", "two"):
        assert (
            cache.response("page", subject, lambda value=value: value, vary=("x" * 4097,)).text
            == value
        )
