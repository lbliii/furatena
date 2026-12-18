"""Shared test helpers for constructing small Furatena apps."""

from __future__ import annotations

import os
import shutil
from html.parser import HTMLParser
from pathlib import Path
from xml.etree.ElementTree import Element, TreeBuilder


class _DocumentParser(HTMLParser):
    """Read a rendered HTML document into a tree for structural assertions."""

    def __init__(self) -> None:
        super().__init__()
        self.tree = TreeBuilder()
        self.tree.start("document", {})

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tree.start(tag, {name: value or "" for name, value in attrs})
        if tag in {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }:
            self.tree.end(tag)

    def handle_endtag(self, tag: str) -> None:
        self.tree.end(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tree.start(tag, {name: value or "" for name, value in attrs})
        self.tree.end(tag)

    def handle_data(self, data: str) -> None:
        self.tree.data(data)


def parse_html(source: str) -> Element:
    parser = _DocumentParser()
    parser.feed(source)
    parser.close()
    parser.tree.end("document")
    return parser.tree.close()


def write_minimal_docs_yaml(path: Path, *, i18n: bool = False) -> None:
    """Write a small docs.yaml suitable for temporary test apps.

    The production app config references product-specific data files. Tests that
    only need app wiring should use this helper so they declare their fixture
    dependencies explicitly.
    """
    i18n_block = ""
    if i18n:
        i18n_block = """
i18n:
  default_language: en
  languages:
    - { code: en, name: English }
    - { code: es, name: Espanol }
"""
    path.write_text(
        f"""
shell: shell.html
views:
  doc: views/doc.html
  doc_list: views/doc_list.html
  api_reference: views/api_reference.html
  home: views/home.html
  default: views/doc.html
theme:
  use: vanilla
  id: furatena
  templates: theme/templates
{i18n_block}
""".strip()
        + "\n",
        encoding="utf-8",
    )


def write_inline_mounts(
    docs_yaml: Path,
    content_root: Path,
    *,
    mount_id: str = "chirp",
    label: str = "Test",
    url_prefix: str = "",
) -> None:
    """Append an inline mounts: block to docs.yaml (replacing any existing mounts: block)."""
    import yaml

    rel = os.path.relpath(content_root, docs_yaml.parent)
    mount_entry: dict[str, object] = {
        "id": mount_id,
        "label": label,
        "content_root": Path(rel).as_posix(),
        "default": True,
    }
    if url_prefix:
        mount_entry["url_prefix"] = url_prefix
    if docs_yaml.is_file():
        data = yaml.safe_load(docs_yaml.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            data = {}
    else:
        data = {}
    data["mounts"] = [mount_entry]
    docs_yaml.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def copy_app_theme(app_root: Path, source_app_root: Path) -> None:
    theme_src = source_app_root / "theme"
    if theme_src.is_dir():
        shutil.copytree(theme_src, app_root / "theme")


def write_artwork_pack(root: Path) -> Path:
    """A content image, a replaceable decoration and built-in art in one pack."""
    import json

    import yaml

    target = root / "presentation" / "studio"
    target.mkdir(parents=True)
    template = target / "templates" / "views" / "home.html"
    template.parent.mkdir(parents=True)
    template.write_text("""<html>
    <head>{% include "partials/head_meta.html" %}</head>
    <body><main id="page-root">
    {% if fura_brand() and fura_brand().images.get("studio.cover") %}
    {% let cover = fura_brand().images["studio.cover"] %}
    <img src="{{ cover.src }}" alt="{{ cover.alt }}">
    {% else %}<p>No image</p>{% end %}
    </main></body></html>""")
    slot = {
        "kind": "required",
        "width": 1200,
        "height": 600,
        "purpose": "Cover illustration",
        "crop": "Keep the subject centered.",
        "decorative": False,
        "fallback": "Supply before publishing.",
    }
    manifest = target / "presentation-pack.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "id": "studio",
                "version": "1.0.0",
                "type": "override",
                "render_context_api_version": "1",
                "runtime": "*",
                "assets": [],
                "capabilities": ["templates"],
                "requires_trust": [],
                "templates": {"home": "templates/views/home.html"},
                "artwork": {
                    "cover": slot,
                    "mark": dict(slot, kind="optional", decorative=True, fallback="Leave empty."),
                    "poster": dict(
                        slot, kind="bundled", decorative=True, fallback="Built into the theme."
                    ),
                },
            }
        )
    )
    docs = root / "docs.yaml"
    config = yaml.safe_load(docs.read_text())
    config.setdefault("presentation", {})["overrides"] = ["studio"]
    docs.write_text(yaml.safe_dump(config))
    return manifest
