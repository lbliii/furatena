"""Check the Studio toolbar at edit time. See docs/DESIGN.md, Studio interaction targets."""

from __future__ import annotations

import argparse
import re
import time
from html.parser import HTMLParser
from pathlib import Path

import tinycss2
from kida import Environment
from kida.exceptions import TemplateError

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("app/site_templates/pages/views/author_studio.plume")
VIEWS = (
    Path("app/theme/views/author_studio.html"),
    Path("src/furatena/themes/docs/views/author_studio.html"),
)
THEME = Path("src/furatena/themes/furatena/assets/css/chirp-theme.css")
READER = THEME.parent / "components/docs-reader.css"
AUTHOR = THEME.parent / "components/studio.css"
SCALES = (
    THEME.parent / "tokens/foundation.css",
    Path("src/furatena/catalog/browser_assets/css/reader-scale.css"),
)
FILES = (SOURCE, *VIEWS, THEME, AUTHOR, READER, *SCALES)


class Toolbar(HTMLParser):
    """Collect actual control names after Kida has resolved conditions and variables."""

    def __init__(self) -> None:
        super().__init__()
        self.controls = []
        self.action = None
        self.text = []

    def handle_starttag(self, tag, attrs) -> None:
        attributes = {key: value or "" for key, value in attrs}
        if tag == "input" and attributes.get("type") in ("submit", "button"):
            self.controls.append((tag, attributes, attributes.get("value", "")))
        elif tag in ("a", "button", "summary") or attributes.get("role") == "button":
            self.action = tag, attributes
            self.text = []

    def handle_data(self, data) -> None:
        if self.action:
            self.text.append(data)

    def handle_endtag(self, tag) -> None:
        if self.action and tag == self.action[0]:
            self.controls.append((*self.action, " ".join("".join(self.text).split())))
            self.action = None


def check_header(header: str, mode: str) -> list[str]:
    studio = dict(
        mode=mode,
        saved=False,
        title="Page",
        visibility="draft",
        file_label="page.md",
        source_path="docs/page.md",
        slug="docs/page",
        source_regions=[],
        page_url="/docs/page/" if mode == "edit" else None,
        source_revision="revision",
        review=dict(available=False, can_inspect=mode == "edit"),
    )
    html = Environment().from_string(header).render(author_studio=studio, docs_icon=lambda name: "")
    bar = Toolbar()
    bar.feed(html)
    bar.close()
    errors = []
    file_action = "Create file" if mode == "create" else "Update file"
    for _, attrs, text in bar.controls:
        name = attrs.get("aria-label", text)
        title = attrs.get("title", "")
        if any(re.search(r"\bsave\b", value, re.I) for value in (text, name, title)):
            errors.append("Private drafts autosave. Remove the Save action and use Review.")
        # Bold and italic display one-letter glyphs with full spoken names.
        glyph = attrs.get("data-format") in ("bold", "italic") and text in ("B", "I")
        if text and not glyph and (name != text or (title and title != text)):
            errors.append(f"Match the accessible name and tooltip to {text!r}.")
    for tag, label in (("summary", "Review"), ("button", file_action)):
        if not any(kind == tag and text == label for kind, _, text in bar.controls):
            errors.append(f"Use {label!r} for the {mode} flow.")
    return errors


# Scope size rules to toolbar controls. Popover dimensions, decoration, media
# breakpoints and token definitions are separate from the controls' hit areas.
TOOLBAR = re.compile(
    r"\.fura-(?:writing-bar|studio-crumb|studio-modes|format-tools|document-state|save-state)\b"
    r"|\.fura-(?:review|page-options|menu)\b(?:\s*>?\s*summary\b|\s*$)"
    r"|\[data-(?:studio-view|draft-retry|open-recovery)\b"
)
BOX = re.compile(
    r"(?:min-|max-)?(?:width|height|inline-size|block-size)|(?:column-|row-)?gap|padding(?:-.+)?"
)
ALIASES = {"--studio-control": "--reader-row", "--studio-tool": "--reader-target"}


def _declarations(rules, selector=""):
    for rule in rules:
        if rule.type == "declaration":
            yield selector, rule
        elif rule.type in ("qualified-rule", "at-rule") and rule.content is not None:
            scope = selector
            if rule.type == "qualified-rule":
                scope += " " + tinycss2.serialize(rule.prelude).strip()
            yield from _declarations(tinycss2.parse_blocks_contents(rule.content), scope)


def _literal_size(tokens):
    for token in tokens:
        if token.type == "dimension" and token.value:
            return True
        if (
            token.type == "function"
            and token.lower_name != "var"
            and _literal_size(token.arguments)
        ):
            return True
        if token.type == "() block" and _literal_size(token.content):
            return True
    return False


def check_css(css: str, reader: str, path: Path = AUTHOR) -> list[str]:
    rules = list(_declarations(tinycss2.parse_stylesheet(css)))
    tokens = {prop.name for _, prop in rules if prop.name.startswith("--")}
    tokens.update(prop.name for _, prop in _declarations(tinycss2.parse_stylesheet(reader)))
    errors = []
    for selector, prop in rules:
        alias = ALIASES.get(prop.name)
        if not alias and (
            not TOOLBAR.search(selector) or "::" in selector or ".fura-popover" in selector
        ):
            continue
        value = tinycss2.serialize(prop.value).strip()
        where = f"{path}:{prop.source_line}: {prop.name}"
        refs = re.findall(r"var\(\s*(--[\w-]+)", value)
        for token in refs:
            if token not in tokens:
                errors.append(f"{where} uses undefined token {token}.")
        if alias and alias not in refs:
            errors.append(f"{where} must use var({alias}).")
        if BOX.fullmatch(prop.name) and _literal_size(prop.value):
            errors.append(f"{where} uses {value}. Use a Studio or reader sizing token.")
    return errors


def check(root: Path) -> list[str]:
    errors = []
    source = (root / SOURCE).read_text()
    header = re.search(r"<header\b.*?</header>", source, re.S)
    if not header:
        errors.append(f"{SOURCE}: missing Studio header.")
    else:
        line = source.count("\n", 0, header.start()) + 1
        for mode in ("create", "edit"):
            for message in check_header(header.group(), mode):
                errors.append(f"{SOURCE}:{line}: {mode}: {message}")
        for view in VIEWS:
            if header.group() not in (root / view).read_text():
                errors.append(f"{view}: stale Studio header. Run sh app/site_templates/render.sh.")
    theme = (root / THEME).read_text()
    author = (root / AUTHOR).read_text()
    reader = "\n".join((root / path).read_text() for path in (READER, *SCALES))
    errors.extend(check_css(theme, author + reader, THEME))
    errors.extend(check_css(author, theme + reader, AUTHOR))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--watch", action="store_true", help="Recheck saved files until interrupted"
    )
    args = parser.parse_args()
    last = None
    while True:
        stamp = tuple((ROOT / p).stat().st_mtime_ns if (ROOT / p).exists() else None for p in FILES)
        if last != stamp:
            last = stamp
            try:
                errors = check(ROOT)
            except TemplateError as exc:
                errors = [f"{SOURCE}: {exc}"]
            except (OSError, ValueError) as exc:
                errors = [str(exc)]
            print("\n".join(errors) or "Studio toolbar design checks passed.", flush=True)
            if not args.watch:
                return int(bool(errors))
        time.sleep(0.35)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
