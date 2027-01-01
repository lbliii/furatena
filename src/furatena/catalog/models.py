"""Doc catalog data models."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any, NoReturn

from patitas.nodes import Document

from furatena.catalog.ast_store import PackedSidecar

__all__ = ["DocNode", "TocEntry"]


class _FrozenMeta(dict[str, Any]):
    """Immutable metadata mapping that still copies, pickles, and serializes."""

    def _immutable(self) -> NoReturn:
        raise TypeError("DocNode.meta is immutable")

    def __setitem__(self, key: str, value: Any) -> None:
        self._immutable()

    def __delitem__(self, key: str) -> None:
        self._immutable()

    def clear(self) -> None:
        self._immutable()

    def pop(self, key: object, default: Any = None) -> Any:
        self._immutable()

    def popitem(self) -> tuple[str, Any]:
        self._immutable()

    def setdefault(self, key: str, default: Any = None) -> Any:
        self._immutable()

    def update(self, *args: Any, **kwargs: Any) -> None:
        self._immutable()

    def __ior__(self, value: object) -> _FrozenMeta:
        self._immutable()

    def __copy__(self) -> _FrozenMeta:
        return _FrozenMeta(self)

    def __deepcopy__(self, memo: dict[int, object]) -> _FrozenMeta:
        return _FrozenMeta(
            {deepcopy(key, memo): deepcopy(value, memo) for key, value in self.items()}
        )


@dataclass(frozen=True, slots=True)
class TocEntry:
    """One heading in a document table of contents."""

    anchor: str
    text: str
    depth: int


@dataclass(frozen=True, slots=True)
class ContentHeading:
    """One heading extracted from Patitas content IR."""

    level: int
    text: str
    anchor: str
    line: int | None = None


@dataclass(frozen=True, slots=True)
class ContentLink:
    """One link extracted from Patitas content IR or reference roles."""

    href: str
    text: str
    line: int | None = None
    mount: str | None = None
    domain: str | None = None
    inventory_id: str | None = None
    resolved: bool = True


@dataclass(frozen=True, slots=True)
class ContentDirective:
    """One directive block extracted from Patitas content IR."""

    name: str
    options: dict[str, Any]
    line: int | None = None


@dataclass(frozen=True, slots=True)
class ContentIR:
    """Normalized structured content extracted from any source adapter."""

    headings: tuple[ContentHeading, ...] = ()
    links: tuple[ContentLink, ...] = ()
    directives: tuple[ContentDirective, ...] = ()
    features: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class SectionChunk:
    """One heading-bounded section of page text for search and export."""

    id: str
    heading: str
    depth: int
    text: str


class _AstJSON:
    """Dataclass descriptor exposing the existing string field on demand.

    A source page already owns an immutable Patitas document. A frozen page
    instead owns the exact original string, including noncanonical JSON.
    Never cache the conversion or scanning all nodes would retain both.
    """

    def __get__(self, node: DocNode | None, owner: type[DocNode]) -> str | None:
        if node is None:
            return None  # Dataclass constructor default.
        payload = node._ast_payload
        if isinstance(payload, Document):
            from furatena.catalog.ast_store import document_to_json

            return document_to_json(payload)
        if isinstance(payload, PackedSidecar):
            return payload.text()
        return payload

    def __set__(self, node: DocNode, payload: Document | PackedSidecar | str | None) -> None:
        object.__setattr__(node, "_ast_payload", payload)


class _AstStorage:
    _ast_payload: Document | PackedSidecar | str | None


# slots=True would replace the descriptor with a plain member slot.
@dataclass(frozen=True)
class DocNode(_AstStorage):
    """One indexed documentation page."""

    url: str
    slug: str
    title: str
    description: str
    layout: str
    weight: int
    section: str
    tags: frozenset[str]
    body_md: str
    body_html: str
    toc: tuple[TocEntry, ...]
    source_path: str
    meta: Mapping[str, Any] = field(default_factory=dict)
    mount: str = "chirp"
    edition: str = "latest"
    lang: str = "en"
    translation_key: str | None = None
    section_root: bool = False
    html_path: str | None = None
    content_ir: ContentIR | None = None
    ast_json: _AstJSON = _AstJSON()
    content_format: str = "patitas-markdown"
    body_text: str = ""
    sections: tuple[SectionChunk, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.meta, _FrozenMeta):
            object.__setattr__(self, "meta", _FrozenMeta(self.meta))

    @cached_property
    def _search_text_fields(self) -> tuple[str, str, str, str, str, str]:
        """Normalized immutable fields live only as long as this page revision."""
        path = " ".join(
            part for part in (self.url, self.slug, self.source_path, self.section) if part
        )
        return (
            self.title.lower(),
            self.description.lower(),
            path.lower(),
            " ".join(sorted(self.tags)).lower(),
            self.body_text.lower(),
            " ".join(entry.text for entry in self.toc).lower(),
        )

    @cached_property
    def _search_meta_text(self) -> str:
        """Lowercased searchable metadata for this immutable page revision."""
        values: list[str] = []
        for key in (
            "keywords",
            "aliases",
            "summary",
            "source",
            "source_provider",
            "content_format",
        ):
            value = self.meta.get(key)
            if value is not None:
                values.extend(_flatten_meta(value))
        return " ".join(values).lower() if values else ""

    @cached_property
    def _search_toc_terms(self) -> tuple[str, ...]:
        """Normalized TOC labels used by route-qualified search."""
        from furatena.catalog.search_routes import page_terms

        return tuple(page_terms(entry.text.lower()) for entry in self.toc)

    @cached_property
    def _search_route_fields(self) -> tuple[str, bool, bool]:
        """Precomputed route leaf and title flags for lock-free concurrent search."""
        from furatena.catalog.search_routes import route_fields

        return route_fields(self.url, self.title)

    @cached_property
    def _ast_fingerprint(self) -> int:
        # Incremental validation compares every page after each edit. Retain
        # only its small fingerprint across sweeps.
        return hash(self.ast_json or "")

    @property
    def nav_title(self) -> str:
        """Use a short author-supplied label only in navigation."""
        label = self.meta.get("nav_title")
        return label.strip() if isinstance(label, str) and label.strip() else self.title

    @property
    def has_ast(self) -> bool:
        """Whether the page can supply a native AST sidecar."""
        return bool(self._ast_payload)

    @property
    def view_kind(self) -> str:
        """Author-facing page kind (front matter ``layout`` / ``kind``)."""
        return self.layout

    @property
    def body_source(self) -> str:
        """Authoring-format source body (alias for legacy ``body_md`` field)."""
        return self.body_md

    @property
    def node_id(self) -> str:
        return make_node_id(self.mount, self.edition, self.slug)


@dataclass(frozen=True, slots=True)
class SourceLifecycleRecord:
    """Lifecycle-relevant metadata for one source file."""

    path: Path
    source_path: str
    url: str
    slug: str
    mount: str
    meta: dict[str, Any]
    body: str
    body_offset: int = 0


def _flatten_meta(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float, bool)):
        return [str(value)]
    if isinstance(value, Mapping):
        items: list[str] = []
        for child in value.values():
            items.extend(_flatten_meta(child))
        return items
    if isinstance(value, (list, tuple, set, frozenset)):
        items = []
        for child in value:
            items.extend(_flatten_meta(child))
        return items
    return []


def make_node_id(mount: str, edition: str, slug: str) -> str:
    """Stable node identifier across mounts and editions."""
    normalized = slug.strip("/") or "index"
    return f"{mount}:{edition}:{normalized}"


def title_is_first_heading(node: Any) -> bool:
    """Only consider a title confirmed by the Markdown parser."""
    headings = getattr(getattr(node, "content_ir", None), "headings", ())
    return bool(headings and headings[0].level == 1 and headings[0].text == node.title)


def has_leading_title(node: Any) -> bool:
    """Match a leading ATX title, including the code spans generated by autodoc."""
    if not title_is_first_heading(node):
        return False
    first = node.body_md.lstrip("\r\n").partition("\n")[0].rstrip()
    return first in (f"# {node.title}", f"# `{node.title}`")
