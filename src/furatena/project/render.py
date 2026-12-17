"""Fill project templates and expand command blocks from the project model.

Markdown files never type a Furatena command by hand. They hold a block:

    <!-- fura:commands quickstart -->
    ...generated...
    <!-- /fura:commands -->

`fura project sync` rewrites every block from the model, and a test fails when
a block is stale or a guarded document restates a command outside a block.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from importlib.resources import files
from pathlib import Path

from furatena.project.spec import (
    APP_LAYOUT,
    DEFAULT_SPEC,
    ROOT_LAYOUT,
    Layout,
    ProjectSpec,
    Step,
)

_TOKEN = re.compile(r"@@([A-Z_]+)@@")
_OPEN = r"<!-- fura:commands (?P<name>[a-z-]+)(?: layout=(?P<layout>root|app))? -->"
_BLOCK = re.compile(_OPEN + r"\n(?:.*?\n)??<!-- /fura:commands -->", re.DOTALL)
_OPEN_RE = re.compile(_OPEN)
_CLOSE = "<!-- /fura:commands -->"

LAYOUTS: Mapping[str, Layout] = {"root": ROOT_LAYOUT, "app": APP_LAYOUT}


class CommandBlockError(ValueError):
    """A command block is malformed or names an unknown block."""


def template(name: str) -> str:
    return files("furatena.project").joinpath("templates", name).read_text(encoding="utf-8")


def fill(text: str, values: Mapping[str, str]) -> str:
    """Replace every ``@@NAME@@`` token; an unknown or leftover token is an error."""

    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in values:
            raise KeyError(f"The project template uses an unknown token @@{key}@@.")
        return values[key]

    rendered = _TOKEN.sub(replace, text)
    if "@@" in rendered:
        raise ValueError(
            "The project template still contains an unrendered @@ token after filling."
        )
    return rendered


def base_values(spec: ProjectSpec, layout: Layout) -> dict[str, str]:
    return {
        "UV_PYTHON": spec.uv_python,
        "REQUIRES_PYTHON": spec.runtime.requires_python,
        "INSTALL": spec.install(),
        "SERVE": spec.command(Step.SERVE, layout),
        "CHECK": spec.command(Step.CHECK, layout),
        "BUILD": spec.command(Step.BUILD, layout),
        "APP_ROOT": layout.app_root.as_posix(),
        "PUBLIC_DIR": layout.output("public"),
    }


def fence(lines: Sequence[str], language: str = "sh") -> str:
    return "\n".join([f"```{language}", *lines, "```"])


def _preview_note() -> str:
    return "Open the printed URL and edit a page under `content/`."


def quickstart(spec: ProjectSpec = DEFAULT_SPEC, layout: Layout = ROOT_LAYOUT) -> str:
    """The one quickstart: create a site, preview it, then build it."""
    public = layout.output("public")
    return "\n".join(
        [
            fence(
                [spec.install(), f"cd {spec.starter_directory}", spec.command(Step.SERVE, layout)]
            ),
            "",
            _preview_note(),
            "",
            f"Build the static site into `{public}/`:",
            "",
            fence([spec.command(Step.BUILD, layout)]),
        ]
    )


def starter_quickstart(spec: ProjectSpec = DEFAULT_SPEC, layout: Layout = ROOT_LAYOUT) -> str:
    """The same quickstart for a site that `fura init` already created."""
    return "\n".join(
        [
            fence([spec.command(Step.SERVE, layout)]),
            "",
            _preview_note(),
            "",
            "Build the static site into `public/`:",
            "",
            fence([spec.command(Step.BUILD, layout)]),
        ]
    )


def install(spec: ProjectSpec = DEFAULT_SPEC, layout: Layout = ROOT_LAYOUT) -> str:
    return fence([spec.install()])


def pages_workflow_block(spec: ProjectSpec = DEFAULT_SPEC, layout: Layout = ROOT_LAYOUT) -> str:
    from furatena.project.targets import GITHUB_PAGES

    workflow = GITHUB_PAGES.workflow(spec, layout).rstrip("\n")
    return fence(workflow.split("\n"), "yaml")


BLOCKS: Mapping[str, Callable[[ProjectSpec, Layout], str]] = {
    "quickstart": quickstart,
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


def strip_command_blocks(text: str) -> str:
    """Return `text` with every command block removed, to inspect hand-written commands."""
    return _BLOCK.sub("", text)


def repository_root() -> Path:
    return Path(__file__).resolve().parents[3]
