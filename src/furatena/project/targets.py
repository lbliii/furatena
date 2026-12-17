"""Deploy targets. Each target renders its workflow file and its publish steps."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from furatena.project.render import base_values, fence, fill, template
from furatena.project.spec import DEFAULT_SPEC, ROOT_LAYOUT, Layout, ProjectSpec

WORKFLOW_PATH = Path(".github/workflows/docs.yml")


class GitHubPages:
    """Publish the built site to GitHub Pages with actions/deploy-pages."""

    id = "github-pages"

    def workflow(self, spec: ProjectSpec = DEFAULT_SPEC, layout: Layout = ROOT_LAYOUT) -> str:
        return fill(template("github-pages.yml"), base_values(spec, layout))

    def files(
        self, spec: ProjectSpec = DEFAULT_SPEC, layout: Layout = ROOT_LAYOUT
    ) -> Mapping[Path, str]:
        return {WORKFLOW_PATH: self.workflow(spec, layout)}

    def steps(
        self, spec: ProjectSpec = DEFAULT_SPEC, layout: Layout = ROOT_LAYOUT
    ) -> Sequence[str]:
        return (
            "Push the repository to GitHub.",
            "In Settings, open Pages and set Source to GitHub Actions.",
            "Push to the default branch; the deploy job prints the site URL.",
        )


GITHUB_PAGES = GitHubPages()

TARGETS: Mapping[str, GitHubPages] = {GITHUB_PAGES.id: GITHUB_PAGES}


def pages_workflow_block(spec: ProjectSpec = DEFAULT_SPEC, layout: Layout = ROOT_LAYOUT) -> str:
    workflow = GITHUB_PAGES.workflow(spec, layout).rstrip("\n")
    return fence(workflow.split("\n"), "yaml")
