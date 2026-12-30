# /// script
# requires-python = ">=3.14"
# dependencies = [
#   "kida-templates==0.15.0",
#   "plume-pages==0.3.1",
# ]
# ///
"""Compile first-party Plume layouts for Furatena's existing Chirp template loader."""

import argparse
import re
import sys
import tomllib
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory

from plume import Page, analyze, motion
from plume.layout import make_environment
from plume.model import InputSource
from plume.roundtrip import fold, split
from plume.routes import RouteTree

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parents[1]
THEMES = (ROOT / "app/theme", ROOT / "src/furatena/themes/docs")
SPECIAL = {
    # Standalone Plume examples are rendered for review outside the runtime loader.
    "docs_header": SOURCE / "specimens/docs_header.html",
    "docs_modes": SOURCE / "specimens/docs_modes.html",
    "quickstart_outputs": SOURCE / "specimens/quickstart_outputs.html",
    # Retain the old design showcase for review outside the active theme.
    "partials/gilded_design": SOURCE / "specimens/gilded_design.html",
    "error": ROOT / "src/furatena/catalog/_templates/error.html",
    "specimen": ROOT / "app/templates/partials/doc_article.html",
}
HOST_BLOCK = re.compile(r"{% block host_([a-z_]+) %}{% end %}")
GLOBALS = (
    "csp_nonce",
    "csrf_field",
    "fura_htmx4_preview",
    "fura_htmx_assets",
    "fura_asset_release",
    "build_toc_tree",
    "search_hit_url",
    "search_hit_heading",
    "docs_branding_files",
    "fura_settings",
    "fura_brand",
    "docs_stylesheets",
    "fura_surface_styles",
    "fura_author_mode",
    "fura_author_sse_markup",
    "fura_form_proof",
    "fura_presentation",
    "fura_reader",
    "fura_python_runtime",
    "fura_static_nav_externalized",
    "route_link_attrs",
    "search_partial_attrs",
    "t",
)


def host_only(*args: object, **kwargs: object) -> None:
    raise RuntimeError("Chirp helpers are only callable while serving or exporting the catalog")


def hosted_layout(path: Path, name: str, bindings: dict) -> str:
    """Validate the standalone body before linking trusted host components.

    Keep dynamic expressions for the request's Kida environment, just as
    Plume's Chirp plugin does. Furatena supplies its own document and blocks.
    """
    env = make_environment()
    for helper in GLOBALS:
        env.globals[helper] = host_only
    for field in (
        "doc_body",
        "boost_doc_links",
        "html_attrs",
        "node_toc_items",
        "highlight_search",
        "response_examples",
    ):
        env.filters[field] = host_only
    # This nested include inherits imports from both sidebar wrappers.
    if name == "catalog/partials/docs_catalog_sidebar_inner":
        for macro in ("docs_icon", "catalog_rail_mark", "filter_rail"):
            env.globals[macro] = host_only
    prefix = []
    parent = bindings["parents"].get(name)
    if parent:
        prefix.append('{% extends "' + parent + '" %}')
    for component, symbols in bindings["imports"].get(name, {}).items():
        prefix.append('{% from "' + component + '" import ' + symbols + " %}")
        for symbol in symbols.split(", "):
            env.globals[symbol] = host_only

    result = analyze(path.read_text(encoding="utf-8"), path, env=env)
    if result.report.diagnostics:
        raise ValueError("\n".join(d.format(str(path)) for d in result.report.diagnostics))
    doc = result.document
    body = result.layout_source
    if doc is None or body is None or result.template is None:
        raise ValueError(f"{path}: Plume did not compile the layout")
    if doc.interactions or doc.live or doc.keeps or doc.meta.route or doc.meta.regions:
        raise ValueError(f"{path}: routes and interactive behavior belong to the Chirp host")
    if any(
        item.state
        or not isinstance(item.source, InputSource)
        or item.source.has_default
        or item.source.query
        for item in doc.data
    ):
        raise ValueError(f"{path}: hosted pages require input fields supplied by Furatena")

    def bind(match: re.Match[str]) -> str:
        slot = match[1]
        if slot in ("appearance", "identity", "structured_data"):
            return (SOURCE / "host" / f"{slot}.html").read_text(encoding="utf-8").rstrip()
        if slot not in bindings["slots"]:
            raise ValueError(f"{path}: unknown host block {slot!r}")
        return '{% include "' + bindings["slots"][slot] + '" %}'

    if prefix:
        preamble = "\n".join(prefix)
        marker = "{% block host_preamble %}{% end %}"
        body = body.replace(marker, preamble, 1) if marker in body else preamble + "\n\n" + body
    linked = HOST_BLOCK.sub(bind, body)
    if re.search(r"{%\s*block\s+host_", linked):
        raise ValueError(f"{path}: host blocks must be empty and use the documented syntax")
    return linked.rstrip("\n") + "\n"


def reader_motion_css(source: str) -> str:
    """Bind the pinned Plume Motion defaults to the shared reader scale."""
    replacements = {
        "160ms ease-out": "var(--ui-duration-160) var(--ui-timing-ease-out)",
        "100ms ease-out": "var(--ui-duration-100) var(--ui-timing-ease-out)",
        "plume-scroll linear": "plume-scroll var(--ui-timing-linear)",
        "opacity: .35;": "opacity: var(--ui-opacity-35);",
    }
    for default, themed in replacements.items():
        if source.count(default) != 1:
            raise ValueError(f"Review Plume Motion defaults after compiler change: {default}")
        source = source.replace(default, themed)
    return source


def compile_pages() -> dict[Path, str]:
    bindings = tomllib.loads((SOURCE / "host.toml").read_text(encoding="utf-8"))
    pages = SOURCE / "pages"
    sources = {
        f.relative_to(pages).with_suffix("").as_posix(): f for f in sorted(pages.rglob("*.plume"))
    }
    for section in ("parents", "imports"):
        if missing := bindings[section].keys() - sources.keys():
            raise ValueError(f"host.toml: {section} without a Plume source: {sorted(missing)}")
    layouts = {name: hosted_layout(path, name, bindings) for name, path in sources.items()}
    for alias, target in bindings["aliases"].items():
        if alias in layouts or target.removesuffix(".html") not in sources:
            raise ValueError(f"host.toml: invalid forwarding view {alias} -> {target}")
        layouts[alias] = '{% extends "' + target + '" %}\n'

    toolbar = Page.load(SOURCE / "toolbar.plume")
    layouts["docs_header"] = toolbar.render().rstrip("\n") + "\n"
    layouts["docs_modes"] = toolbar.render_block("modes").rstrip("\n") + "\n"
    layouts["quickstart_outputs"] = Page.load(SOURCE / "example.plume").render().rstrip("\n") + "\n"
    # A removed source must not leave its former generated template in service.
    for theme in THEMES:
        existing = {
            path.relative_to(theme).with_suffix("").as_posix() for path in theme.rglob("*.html")
        }
        missing = existing - layouts.keys() - {"partials/docs_runtime_scripts"}
        if missing:
            raise ValueError(f"{theme}: templates without Plume sources: {sorted(missing)}")
    if missing := SPECIAL.keys() - layouts.keys():
        raise ValueError(f"Missing Plume sources for {sorted(missing)}")
    catalog = ROOT / "src/furatena/catalog/_templates"
    for folder in ("layouts", "partials", "components"):
        for template in (catalog / folder).glob("*.html"):
            if folder == "components" and not template.name.startswith("doc_"):
                continue
            if template.name in (
                "fura_shell_runtime.html",
                "print_publication.html",
                "directive_tabs_runtime.html",
            ):
                continue
            key = template.relative_to(catalog).with_suffix("").as_posix()
            if "catalog/" + key not in layouts:
                raise ValueError(f"{template}: missing catalog Plume source")
    # Keep Plume a build-time dependency. The catalog fingerprints these
    # assets with the same pipeline as the rest of the reader.
    assets = catalog.parent / "browser_assets"
    package = distribution("plume-pages")
    license_text = package.read_text("licenses/LICENSE")
    if not license_text or "MIT License" not in license_text:
        raise ValueError("Missing Plume license in the compiler wheel")
    notice = f"/*! Plume Motion {package.version} · generated by app/site_templates/build.py\n"
    outputs = {}
    for path, (source, _) in motion.assets(timeline=True, layout=True).items():
        ext = Path(path).suffix.lstrip(".")
        if ext == "css":
            source = reader_motion_css(source)
        outputs[assets / ext / f"plume-motion.{ext}"] = notice + license_text + "*/\n" + source
    for name, html in layouts.items():
        if name.startswith("catalog/"):
            outputs[catalog / (name.removeprefix("catalog/") + ".html")] = html
        elif name.startswith("project/"):
            outputs[ROOT / "app/templates" / (name.removeprefix("project/") + ".html")] = html
        elif name in SPECIAL:
            outputs[SPECIAL[name]] = html
        else:
            for theme in THEMES:
                outputs[theme / f"{name}.html"] = html
    return outputs


def check_toolbar_split() -> None:
    """Whole-header parity alone misses a lost modes fragment."""
    source = SOURCE / "toolbar.plume"
    original = Page.load(source)
    with TemporaryDirectory() as tmp:
        app = Path(tmp) / "app"
        split(source, app)
        projected = RouteTree.load(app).page("page.plume")
        if projected.render() != original.render():
            raise ValueError("Splitting the toolbar changed the header")
        if projected.blocks != original.blocks:
            raise ValueError("Splitting the toolbar changed its named blocks")
        for name in original.blocks:
            if projected.render_block(name) != original.render_block(name):
                raise ValueError(f"Splitting the toolbar changed the {name} block")
        restored = Path(tmp) / "restored"
        fold(app, restored)
        if (restored / source.name).read_bytes() != source.read_bytes():
            raise ValueError("Folding the toolbar changed its source")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report drift without writing")
    args = parser.parse_args()
    if sys._is_gil_enabled():
        parser.error("Use a free-threaded Python 3.14 with PYTHON_GIL=0")
    try:
        outputs = compile_pages()
        if args.check:
            check_toolbar_split()
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    drift = False
    for path, html in outputs.items():
        if path.is_file() and path.read_bytes() == html.encode():
            continue
        if args.check:
            print(
                f"{path.relative_to(ROOT)} differs from Plume source. Run sh app/site_templates/render.sh"
            )
            drift = True
        else:
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(html.encode())
    return int(drift)


if __name__ == "__main__":
    sys.exit(main())
