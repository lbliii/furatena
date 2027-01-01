"""Author mutation store contract and free-threading safety."""

from __future__ import annotations

import fcntl
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from furatena.catalog.access import AccessSubject
from furatena.catalog.author_store import (
    AuthorSourceConflict,
    AuthorSourceNotFound,
    FilesystemAuthorMutationStore,
    InMemoryAuthorMutationStore,
    source_revision,
)
from furatena.catalog.authoring import (
    author_apply_edit,
    author_new,
    author_read_source,
    author_transition,
)
from furatena.catalog.registry import load_mounts
from furatena.cli.main import main


@pytest.fixture(params=("memory", "filesystem"))
def author_store(request: pytest.FixtureRequest, tmp_path: Path):
    if request.param == "memory":
        return InMemoryAuthorMutationStore(), tmp_path / "memory.md"
    return FilesystemAuthorMutationStore(), tmp_path / "filesystem.md"


def test_author_store_create_read_replace_contract(author_store) -> None:
    store, path = author_store
    initial = "# Initial\n"
    changed = "# Changed\n"

    assert store.exists(path) is False
    with pytest.raises(AuthorSourceNotFound):
        store.read(path)
    with pytest.raises(AuthorSourceNotFound):
        store.replace(path, changed, expected_revision=source_revision(initial))

    created = store.create(path, initial)
    assert created.path == path.resolve()
    assert created.source == initial
    assert created.revision == source_revision(initial)
    assert store.exists(path) is True
    assert store.read(path) == created

    with pytest.raises(AuthorSourceConflict) as duplicate:
        store.create(path, changed)
    assert duplicate.value.current_revision == created.revision

    with pytest.raises(AuthorSourceConflict) as missing_revision:
        store.replace(path, changed, expected_revision=None)
    assert missing_revision.value.current_revision == created.revision

    with pytest.raises(AuthorSourceConflict) as stale:
        store.replace(path, changed, expected_revision=source_revision("stale"))
    assert stale.value.current_revision == created.revision
    assert store.read(path) == created

    replaced = store.replace(path, changed, expected_revision=created.revision)
    assert replaced.source == changed
    assert replaced.revision == source_revision(changed)
    assert store.read(path) == replaced


def test_in_memory_author_store_does_not_claim_durability(tmp_path: Path) -> None:
    path = tmp_path / "virtual.md"
    first = InMemoryAuthorMutationStore()
    first.create(path, "# Process local\n")

    assert path.exists() is False
    assert first.exists(path) is True
    assert InMemoryAuthorMutationStore().exists(path) is False


def test_author_operations_use_injected_store_instead_of_raw_files(tmp_path: Path) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "Stored Authoring"])
    mounts = load_mounts(app_root / "docs.yaml", repo_root=app_root)
    target = app_root / "content" / "docs" / "get-started.md"
    disk_source = target.read_text(encoding="utf-8")
    store = InMemoryAuthorMutationStore({target: disk_source})
    subject = AccessSubject.from_values(actor="store-test", roles=["admin"])

    read, source = author_read_source(
        "docs/get-started", mounts=mounts, subject=subject, store=store
    )
    assert read.ok and source == disk_source and read.source_revision

    edited = author_apply_edit(
        "docs/get-started",
        mounts=mounts,
        subject=subject,
        old_text="# Get started",
        new_text="# Stored edit",
        expected_revision=read.source_revision,
        confirmed=True,
        store=store,
    )
    assert edited.ok and edited.source_revision
    assert "# Stored edit" in store.read(target).source

    published = author_transition(
        "publish",
        "docs/get-started",
        mounts=mounts,
        subject=subject,
        expected_revision=edited.source_revision,
        confirmed=True,
        store=store,
    )
    assert published.ok

    created = author_new(
        "docs/virtual-draft",
        mounts=mounts,
        subject=subject,
        confirmed=True,
        store=store,
    )
    assert created.ok and created.target_path is not None
    assert store.exists(created.target_path) is True
    assert created.target_path.exists() is False
    assert target.read_text(encoding="utf-8") == disk_source


def test_author_read_source_finds_mdx_page_by_slug(tmp_path: Path) -> None:
    app_root = tmp_path / "docs-site"
    main(["init", str(app_root), "--name", "MDX Authoring"])
    mounts = load_mounts(app_root / "docs.yaml", repo_root=app_root)
    target = app_root / "content" / "docs" / "mdx-note.mdx"
    source_text = "---\ntitle: MDX Note\n---\n\n<Note>\nWatch out\n</Note>\n"
    target.write_text(source_text, encoding="utf-8")
    subject = AccessSubject.from_values(actor="mdx-author", roles=["admin"])

    read, source = author_read_source("docs/mdx-note", mounts=mounts, subject=subject)
    assert read.ok
    assert source == source_text
    assert read.target_path == target.resolve()

    markdown, markdown_source = author_read_source(
        "docs/get-started", mounts=mounts, subject=subject
    )
    assert markdown.ok and markdown_source is not None
    assert markdown.target_path == (app_root / "content" / "docs" / "get-started.md").resolve()


@pytest.mark.parametrize("backend", ("memory", "filesystem"))
def test_author_store_allows_only_one_simultaneous_compare_and_swap(
    backend: str,
    tmp_path: Path,
) -> None:
    store = (
        InMemoryAuthorMutationStore() if backend == "memory" else FilesystemAuthorMutationStore()
    )
    path = tmp_path / f"{backend}-race.md"
    initial = store.create(path, "# Initial\n")
    barrier = Barrier(2)

    def replace(source: str) -> str:
        barrier.wait()
        try:
            store.replace(path, source, expected_revision=initial.revision)
        except AuthorSourceConflict:
            return "conflict"
        return "replaced"

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = tuple(executor.map(replace, ("# Writer A\n", "# Writer B\n")))

    assert sorted(outcomes) == ["conflict", "replaced"]
    assert store.read(path).source in {"# Writer A\n", "# Writer B\n"}


def _race_writer(path: Path, revision: str | None, source: str, gate) -> str:
    store = FilesystemAuthorMutationStore()
    gate.wait(timeout=15)
    try:
        if revision is None:
            store.create(path, source)
        else:
            store.replace(path, source, expected_revision=revision)
    except AuthorSourceConflict:
        return "conflict"
    return source


@pytest.mark.parametrize("creating", [True, False])
def test_independent_writer_processes_have_one_winner(
    tmp_path: Path, creating: bool, monkeypatch
) -> None:
    # Spawned workers import this helper independently of pytest importlib mode.
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    path = tmp_path / "race.md"
    store = FilesystemAuthorMutationStore()
    revision = None if creating else store.create(path, "base").revision
    context = multiprocessing.get_context("spawn")
    with context.Manager() as manager, ProcessPoolExecutor(2, mp_context=context) as pool:
        gate = manager.Barrier(2)
        futures = [pool.submit(_race_writer, path, revision, value, gate) for value in ("a", "b")]
        results = [future.result(timeout=30) for future in futures]
    assert results.count("conflict") == 1
    assert FilesystemAuthorMutationStore().read(path).source == next(
        value for value in results if value != "conflict"
    )
    assert list(tmp_path.iterdir()) == [path]


def test_compare_and_commit_hold_the_same_directory_lock(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "page.md"
    store = FilesystemAuthorMutationStore()
    initial = store.create(path, "old")
    path.chmod(0o640)
    original_read = store._read_unlocked
    original_replace = os.replace
    checks = []

    def check_lock():
        other = os.open(tmp_path, os.O_RDONLY)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            checks.append(True)
        finally:
            os.close(other)

    def read(key):
        check_lock()
        return original_read(key)

    def commit(stage, target):
        check_lock()
        assert path.read_text() == "old"
        assert stage.read_text() == "new"
        original_replace(stage, target)

    monkeypatch.setattr(store, "_read_unlocked", read)
    monkeypatch.setattr(os, "replace", commit)
    store.replace(path, "new", expected_revision=initial.revision)
    assert checks == [True, True]
    assert path.stat().st_mode & 0o777 == 0o640


@pytest.mark.parametrize("creating", [True, False])
def test_failed_stage_preserves_previous_source(
    tmp_path: Path, monkeypatch, creating: bool
) -> None:
    store = FilesystemAuthorMutationStore()
    path = tmp_path / "page.md"
    if not creating:
        store.create(path, "original")

    def fail_sync(fd):
        raise OSError("staging failed")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", fail_sync)
        with pytest.raises(OSError, match="staging failed"):
            if creating:
                store.create(path, "lost")
            else:
                store.replace(path, "lost", expected_revision=source_revision("original"))
    assert list(tmp_path.iterdir()) == ([] if creating else [path])
    if creating:
        store.create(path, "original")
    assert store.read(path).source == "original"
    store.replace(path, "retry", expected_revision=source_revision("original"))


def test_organize_reverts_earlier_replacements_if_a_sibling_fails(
    tmp_path: Path, monkeypatch
) -> None:
    store = FilesystemAuthorMutationStore()
    items = [store.create(tmp_path / f"{name}.md", name) for name in ("a", "b")]
    replace = os.replace

    def fail_second(stage, path):
        if path == items[1].path:
            raise OSError("second file failed")
        replace(stage, path)

    monkeypatch.setattr(os, "replace", fail_second)
    with pytest.raises(OSError, match="second file failed"):
        store.organize(items, {item.path: "updated" for item in items})
    assert [store.read(item.path) for item in items] == items


def test_organize_preserves_unrelated_source() -> None:
    from furatena.catalog._studio_pages import _patch

    original = "---\ntitle: 'Page'  # keep\nredirect_from:\n  - /docs/first/\n  - /docs/second/\norder: 42  # rank\n---\n\n**Body**\n"
    updated = _patch(original, "redirect_from", ["/docs/third/"])
    assert updated == original.replace(
        "redirect_from:\n  - /docs/first/\n  - /docs/second/", 'redirect_from: ["/docs/third/"]'
    )
    assert _patch(updated, "order", 15) == updated.replace("42", "15")
