"""Export a public catalog selection to standalone Portable Markdown documents."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from furatena.catalog.export_selection import select_export_nodes
from furatena.catalog.seo import canonical_url

if TYPE_CHECKING:
    from furatena.catalog.models import DocNode


@dataclass(frozen=True, slots=True)
class PMDResult:
    paths: tuple[Path, ...]
    warnings: tuple[str, ...]


class PMDReviewRequired(ValueError):
    """The caller requested no output for lossy translations."""


def _translator() -> Any:
    # Patitas 0.4.0 on PyPI predates the experimental export module.
    try:
        module = import_module("patitas.export")
    except ModuleNotFoundError as exc:
        if exc.name != "patitas.export":
            raise
        module = None
    translate = getattr(module, "export_pmd", None)
    if translate is None:
        raise ValueError(
            "Install a Patitas build with PMD support or run uv run --with-editable "
            "/path/to/patitas fura pmd with your export options."
        )
    return translate


def _filename(node: DocNode) -> str:
    # Do not interpret catalog URLs or author-supplied slugs as filesystem paths.
    slug = re.sub(r"[^a-z0-9]+", "-", node.slug.lower()).strip("-")[:80] or "index"
    digest = hashlib.sha256(node.url.encode()).hexdigest()[:12]
    return f"{slug}-{digest}.pmd"


def export_pmd(
    catalog: Any,
    output: Path,
    *,
    page: str | None = None,
    collection: str | None = None,
    base_url: str = "",
    font: Path | None = None,
    strict: bool = False,
) -> PMDResult:
    """Publish one file per selected page only after the entire translation succeeds."""
    if (page is not None and not page.strip()) or (
        collection is not None and not collection.strip("/ ")
    ):
        raise ValueError("Specify a nonempty page or collection for PMD export.")
    if output.exists() or output.is_symlink():
        raise ValueError(f"Choose a new output directory. {output} already exists.")
    base_path = ""
    if base_url:
        origin = urlsplit(base_url)
        base_path = origin.path
        if (
            origin.scheme not in {"https", "http"}
            or not origin.hostname
            or origin.username is not None
            or origin.query
            or origin.fragment
        ):
            raise ValueError(
                "Use an absolute HTTP(S) site URL without credentials, query or fragment."
            )
    _, nodes = select_export_nodes(catalog, page=page, collection=collection)
    if not nodes:
        raise ValueError("Choose a catalog containing public pages for PMD export.")
    translate = _translator()
    face = font.read_bytes() if font else None
    warnings: list[str] = []
    paths: list[Path] = []
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".pmd-") as tmp:
        for node in nodes:
            if node.content_format != "patitas-markdown":
                warnings.append(
                    f"{node.url} omitted. PMD export requires Patitas Markdown, found {node.content_format}."
                )
                continue
            try:
                document, notes = translate(
                    node.body_md,
                    title=node.title,
                    base_path=base_path,
                    path=node.url,
                    base_url=canonical_url(base_url, node.url) if base_url else "",
                    font=face,
                )
            except ValueError as exc:
                raise ValueError(
                    f"Cannot translate {node.url} to PMD. Review the Markdown source. {exc}."
                ) from exc
            warnings.extend(notes)
            name = _filename(node)
            with (Path(tmp) / name).open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(document)
            paths.append(output / name)
        if not paths:
            raise ValueError(warnings[0] + " Select a public Markdown page for the PMD export.")
        if strict and warnings:
            raise PMDReviewRequired(
                f"{warnings[0]} Fix conversion warnings or omit --strict to review the output."
            )
        Path(tmp).rename(output)
    return PMDResult(tuple(paths), tuple(warnings))
