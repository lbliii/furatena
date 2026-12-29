"""Named command blocks. Blocks that describe a deploy target come from that target."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import replace

from furatena.project.render import (
    _BLOCK,
    _CLOSE,
    _OPEN_RE,
    LAYOUTS,
    CommandBlockError,
    base_values,
    fence,
    install,
    quickstart,
    starter_quickstart,
)
from furatena.project.spec import DEFAULT_SPEC, ROOT_LAYOUT, Layout, ProjectSpec
from furatena.project.targets import pages_workflow_block


def _preview(spec: ProjectSpec) -> ProjectSpec:
    return replace(spec, distribution="git+https://github.com/lbliii/furatena.git@main")


def _guide_preview(spec: ProjectSpec, layout: Layout) -> str:
    """Create a disposable preview with the official Git install pinned by init."""
    preview = _preview(spec)
    commands = base_values(spec, layout)
    return fence(
        [
            preview.install("guide-preview"),
            "cd guide-preview",
            commands["BUILD"],
            commands["SITE_EVALS"],
        ]
    )


BLOCKS: Mapping[str, Callable[[ProjectSpec, Layout], str]] = {
    "quickstart": quickstart,
    "preview-install": lambda spec, layout: install(_preview(spec), layout),
    "preview-quickstart": lambda spec, layout: quickstart(_preview(spec), layout),
    "guide-preview": _guide_preview,
    "starter-quickstart": starter_quickstart,
    "install": install,
    "github-pages-workflow": pages_workflow_block,
}


def render_block(name: str, layout: Layout = ROOT_LAYOUT, spec: ProjectSpec = DEFAULT_SPEC) -> str:
    block = BLOCKS.get(name)
    if block is None:
        known = ", ".join(sorted(BLOCKS))
        raise CommandBlockError(f"Unknown command block {name!r}; the known blocks are {known}.")
    return block(spec, layout)


def expand_commands(text: str, spec: ProjectSpec = DEFAULT_SPEC) -> str:
    """Return `text` with the body of every command block rendered from the model."""
    if len(_OPEN_RE.findall(text)) != text.count(_CLOSE):
        raise CommandBlockError(
            "The document has an opening fura:commands block without a matching closing block."
        )

    def replace(match: re.Match[str]) -> str:
        opening = match.group(0).split("\n", 1)[0]
        layout = LAYOUTS[match.group("layout") or "root"]
        return f"{opening}\n{render_block(match.group('name'), layout, spec)}\n{_CLOSE}"

    return _BLOCK.sub(replace, text)
