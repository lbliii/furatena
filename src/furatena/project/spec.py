"""Describe how a Furatena project is installed, run, built and deployed.

Every command a user reads in the README, the starter README, the docs or a
generated workflow comes from here, so those surfaces cannot drift apart.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Protocol


class Step(StrEnum):
    """The everyday steps of a Furatena project, in the order a newcomer meets them."""

    INSTALL = "install"
    INIT = "init"
    SERVE = "serve"
    CHECK = "check"
    BUILD = "build"
    DEPLOY = "deploy"


@dataclass(frozen=True, slots=True)
class Runtime:
    """The interpreter Furatena runs on."""

    python: str = "3.14"
    free_threaded: bool = True

    @property
    def uv_python(self) -> str:
        """The uv Python request, such as ``3.14t``."""
        return f"{self.python}t" if self.free_threaded else self.python

    @property
    def requires_python(self) -> str:
        major, minor = (int(part) for part in self.python.split("."))
        return f">={self.python},<{major}.{minor + 1}"


@dataclass(frozen=True, slots=True)
class Layout:
    """Where the Furatena app lives inside its Git repository."""

    app_root: PurePosixPath = field(default_factory=lambda: PurePosixPath("."))

    @property
    def in_subdirectory(self) -> bool:
        return self.app_root != PurePosixPath(".")

    def output(self, name: str) -> str:
        return name if not self.in_subdirectory else f"{self.app_root.as_posix()}/{name}"


ROOT_LAYOUT = Layout()
APP_LAYOUT = Layout(PurePosixPath("app"))


@dataclass(frozen=True, slots=True)
class ProjectSpec:
    """The runtime and commands shared by every generated file and document."""

    runtime: Runtime = field(default_factory=Runtime)
    distribution: str = "furatena"
    cli: str = "fura"
    starter_directory: str = "my-docs"

    @property
    def uv_python(self) -> str:
        return self.runtime.uv_python

    def install(self, directory: str | None = None) -> str:
        """Create a new site with a runtime uv downloads; nothing else is installed first."""
        name = directory or self.starter_directory
        return f"uvx --python {self.uv_python} --from {self.distribution} {self.cli} init {name}"

    def run(self, arguments: str, layout: Layout = ROOT_LAYOUT) -> str:
        """Run a ``fura`` command inside a project."""
        prefix = (
            f"{self.cli} --app-root {layout.app_root.as_posix()}"
            if layout.in_subdirectory
            else self.cli
        )
        return f"uv run {prefix} {arguments}".rstrip()

    def command(self, step: Step, layout: Layout = ROOT_LAYOUT) -> str:
        match step:
            case Step.INSTALL | Step.INIT:
                return self.install()
            case Step.SERVE:
                return self.run("serve", layout)
            case Step.CHECK:
                return self.run("check --content-only --warnings-as-errors", layout)
            case Step.BUILD:
                return self.run("build", layout)
            case Step.DEPLOY:
                return "git push"
        raise ValueError(step)


DEFAULT_SPEC = ProjectSpec()


class DeployTarget(Protocol):
    """A place a built site is published, owning its workflow file and its docs steps."""

    id: str

    def files(self, spec: ProjectSpec, layout: Layout = ROOT_LAYOUT) -> Mapping[Path, str]: ...

    def steps(self, spec: ProjectSpec, layout: Layout = ROOT_LAYOUT) -> Sequence[str]: ...
