"""init command parser and execution."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from textwrap import dedent
from typing import Any

from furatena import __version__
from furatena.catalog.exceptions import CatalogConfigError
from furatena.cli.commands._shared import CommandCategory, CommandModule
from furatena.cli.contracts import CommandResult, command_name
from furatena.project.blocks import expand_commands
from furatena.project.render import fill, template
from furatena.project.spec import DEFAULT_SPEC
from furatena.project.targets import GITHUB_PAGES
from furatena.project.tutorial import COUNT_EXAMPLE, tutorial_pages

STARTERS = ("minimal", "api-portal", "multi-mount", "governed-preview")
SKINS = ("none", "vanilla")


def _skin_argument(value: str) -> str:
    from furatena.catalog.config import current_skin

    return current_skin(value, "--skin") or value


def _publisher_dependency() -> str:
    """Carry an official Git install into CI without copying arbitrary install URLs."""
    from importlib.metadata import PackageNotFoundError, distribution

    release = f"furatena=={__version__}"
    try:
        origin = distribution("furatena").origin
    except PackageNotFoundError:
        return release
    repository = "https://github.com/lbliii/furatena"
    if getattr(origin, "url", "").removesuffix(".git") not in {
        repository,
        "ssh://git@github.com/lbliii/furatena",
    }:
        return release
    vcs = getattr(origin, "vcs_info", None)
    commit = getattr(vcs, "commit_id", None)
    if (
        getattr(vcs, "vcs", None) == "git"
        and isinstance(commit, str)
        and re.fullmatch("[0-9a-f]{40}", commit)
    ):
        return f"furatena @ git+{repository}.git@{commit}"
    return release


def _repository_files(starter: str, name: str, *, skin: str) -> dict[str, str]:
    dependency = _publisher_dependency()
    project_slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "furatena"
    audiences = {
        "minimal": "A small repo-owned documentation site with the shortest path to static output.",
        "api-portal": "A DevRel portal combining authored guides with an OpenAPI reference.",
        "multi-mount": "A platform documentation hub with independently mounted product, SDK, and operations sources.",
        "governed-preview": "A protected, commit-bound Railway preview with human and agent review surfaces.",
    }
    theme_note = """

## Choose your design

The Docs layout supplies navigation, search and reading tools. Vanilla supplies a
neutral palette. Customize the site brand or add a local override for your own
colors, fonts and components. To start a separate layout, run
`fura theme init presentation/my-layout --type layout` and select
`layout: my-layout` without a skin. See the generated pack README.
"""
    files = {
        "pyproject.toml": fill(
            template("pyproject.toml.tmpl"),
            {
                "PROJECT_NAME": json.dumps(f"{project_slug}-docs"),
                "REQUIRES_PYTHON": DEFAULT_SPEC.runtime.requires_python,
                "DEPENDENCY": json.dumps(dependency),
            },
        ),
        ".python-version": f"{DEFAULT_SPEC.uv_python}\n",
        ".gitignore": dedent(
            """\
            .venv/
            .docs-cache/
            frozen/
            public/
            """
        ),
        **{str(path): body for path, body in GITHUB_PAGES.files(DEFAULT_SPEC).items()},
        "README.md": expand_commands(
            fill(
                template("starter-readme.md"),
                {
                    "NAME": name,
                    "STARTER": starter,
                    "DEPENDENCY": dependency,
                    "AUDIENCE": audiences[starter],
                    "UV_PYTHON": DEFAULT_SPEC.uv_python,
                    "THEME_NOTE": theme_note,
                },
            )
        ),
    }
    if starter == "governed-preview":
        files.update(_governed_preview_repository_files())
        if "git+" in dependency:
            files["Dockerfile"] = files["Dockerfile"].replace(
                "WORKDIR /app",
                "RUN apt-get update && apt-get install -y --no-install-recommends git"
                " && rm -rf /var/lib/apt/lists/*\nWORKDIR /app",
            )
        files[".gitignore"] += ".env.preview\n"
        files["README.md"] += dedent(
            """\

            ## Governed pull-request previews

            The checked-in Railway configuration builds every eligible internal PR from
            its immutable head SHA. Configure the project and sealed reviewer token by
            following `PREVIEWS.md`; then use the generated workflow for one GitHub check
            and one idempotently updated review comment.
            """
        )
    return files


def _governed_preview_repository_files() -> dict[str, str]:
    return {
        "railway.toml": dedent(
            """\
            [build]
            builder = "dockerfile"
            dockerfilePath = "Dockerfile"

            [deploy]
            startCommand = "sh /app/scripts/railway-start.sh"
            healthcheckPath = "/readyz"
            healthcheckTimeout = 300
            restartPolicyType = "on_failure"
            restartPolicyMaxRetries = 3
            numReplicas = 1
            overlapSeconds = 5
            drainingSeconds = 15

            [environments.pr.deploy]
            startCommand = "/usr/bin/env FURA_PR_PREVIEW=1 sh /app/scripts/railway-start.sh"
            numReplicas = 1
            overlapSeconds = 0
            drainingSeconds = 0
            """
        ),
        "Dockerfile": dedent(
            """\
            FROM python:3.14-slim
            COPY --from=ghcr.io/astral-sh/uv:0.10.8 /uv /usr/local/bin/uv
            ENV PYTHONUNBUFFERED=1 PYTHON_GIL=0 UV_PROJECT_ENVIRONMENT=/opt/venv \\
                PATH=/opt/venv/bin:$PATH FURA_MODE=preview FURA_WORKERS=1
            WORKDIR /app
            RUN uv python install 3.14t
            COPY pyproject.toml ./
            RUN uv sync --no-dev --no-install-project --python 3.14t
            ARG FURA_PR_PREVIEW=""
            ARG FURA_PREVIEW_PR_NUMBER=""
            ARG FURA_PREVIEW_SHA=""
            ARG FURA_PREVIEW_REVIEW_URL=""
            ARG RAILWAY_PUBLIC_DOMAIN=""
            ARG RAILWAY_GIT_COMMIT_SHA=""
            ENV FURA_PR_PREVIEW=$FURA_PR_PREVIEW \\
                FURA_PREVIEW_PR_NUMBER=$FURA_PREVIEW_PR_NUMBER \\
                FURA_PREVIEW_SHA=$FURA_PREVIEW_SHA \\
                FURA_PREVIEW_REVIEW_URL=$FURA_PREVIEW_REVIEW_URL \\
                RAILWAY_PUBLIC_DOMAIN=$RAILWAY_PUBLIC_DOMAIN \\
                FURA_BUILD_GIT_SHA=$RAILWAY_GIT_COMMIT_SHA
            COPY . .
            RUN uv sync --no-dev --python 3.14t \\
                && fura --app-root /app build --catalog-only --full --workers 1
            EXPOSE 8000
            CMD ["sh", "/app/scripts/railway-start.sh"]
            """
        ),
        "scripts/railway-start.sh": dedent(
            """\
            #!/usr/bin/env sh
            set -eu
            exec fura --app-root /app serve --preview --host 0.0.0.0 \\
              --port "${PORT:-8000}" --workers 1
            """
        ),
        "scripts/preview_report.py": dedent(
            """\
            #!/usr/bin/env python3
            \"\"\"Verify and publish the governed-preview contract.\"\"\"

            from __future__ import annotations

            from furatena.catalog.preview_reporting import main


            if __name__ == "__main__":
                raise SystemExit(main())
            """
        ),
        ".github/workflows/preview-report.yml": dedent(
            """\
            name: governed preview report

            on:
              pull_request_target:
                types: [opened, reopened, synchronize, closed]
              repository_dispatch:
                types: [furatena-preview]

            permissions:
              contents: read
              checks: write
              pull-requests: write

            jobs:
              report:
                if: >-
                  github.event.action == 'closed' ||
                  (github.event.pull_request.head.repo.full_name == github.repository &&
                   github.event.pull_request.user.type != 'Bot') ||
                  github.event_name == 'repository_dispatch'
                runs-on: ubuntu-latest
                env:
                  GITHUB_TOKEN: ${{ github.token }}
                  FURA_PREVIEW_AUTH_TOKEN: ${{ secrets.FURA_PREVIEW_AUTH_TOKEN }}
                  PR_NUMBER: ${{ github.event.pull_request.number || github.event.client_payload.pr_number }}
                  PREVIEW_STATE: ${{ github.event.action == 'closed' && 'removed' || (github.event_name == 'pull_request_target' && 'queued') || github.event.client_payload.state }}
                  EXPECTED_SHA: ${{ github.event.pull_request.head.sha || github.event.client_payload.expected_sha }}
                  PREVIEW_URL: ${{ github.event.client_payload.preview_url || '' }}
                  DETAILS_URL: ${{ github.event.client_payload.details_url || '' }}
                steps:
                  - uses: actions/checkout@v7.0.0
                    with:
                      ref: ${{ github.event.repository.default_branch }}
                  - uses: astral-sh/setup-uv@v8.2.0
                    with:
                      python-version: "3.14t"
                      enable-cache: true
                  - run: uv sync --no-dev --python 3.14t
                  - run: >-
                      uv run python scripts/preview_report.py
                      --publish
                      --repository "${GITHUB_REPOSITORY}"
                      --pr-number "${PR_NUMBER}"
                      --state "${PREVIEW_STATE}"
                      --expected-sha "${EXPECTED_SHA}"
                      --origin "${PREVIEW_URL}"
                      --details-url "${DETAILS_URL}"
            """
        ),
        ".env.preview.example": dedent(
            """\
            FURA_PR_PREVIEW=1
            FURA_PREVIEW_PR_NUMBER=<pull-request-number>
            FURA_PREVIEW_SHA=<full-head-sha>
            FURA_PREVIEW_REVIEW_URL=https://github.com/<owner>/<repo>/pull/<number>
            # Keep FURA_PREVIEW_AUTH_TOKEN sealed; never commit it here.
            """
        ),
        "PREVIEWS.md": dedent(
            """\
            # Governed previews

            Enable Railway PR Environments from an explicit production base, keep bot
            environments disabled, and deny untrusted forks. Give production a Railway
            domain so each PR receives a unique domain automatically.

            Keep the PR start command in `railway.toml`. It forces protected mode
            from the first boot. The reader cannot start until you configure the
            identity and password, even if Railway deploys before validation finishes.
            Follow the [setup guide](https://furatena.dev/platform/governed-pr-previews/)
            to configure the service and send the ready event to the reporter.

            Inject the four public identity variables from `.env.preview.example` and a
            fresh sealed `FURA_PREVIEW_AUTH_TOKEN` into each ephemeral environment. Never
            pass the token as a Docker build argument. Configure the same token as a
            short-lived GitHub Actions secret only while reporting conformance.

            For a local check, load the token from your secret manager into
            `FURA_PREVIEW_AUTH_TOKEN` and run the reporter from your trusted branch.
            Replace the example origin and commit with the verified deployment values.

            ```bash
            uv run python scripts/preview_report.py \\
              --state ready --origin https://review.example.com \\
              --expected-sha 0123456789abcdef0123456789abcdef01234567
            ```

            Close or merge the PR to remove the environment. Cap previews at one replica,
            disable overlap/draining for ephemeral environments, and close stale PRs to
            bound build minutes and active wall-clock cost.
            """
        ),
    }


def _presentation_block(*, skin: str) -> str:
    if skin == "vanilla":
        return dedent(
            """\
            presentation:
              layout: docs
              skin: vanilla
            """
        )
    # Skinless minimal path: packaged vanilla layout (self-contained CSS).
    return dedent(
        """\
        presentation:
          layout: vanilla
        """
    )


def _extras_block(*, og_images: bool, develop: bool, pdf: bool) -> str:
    disabled = [
        f"  {key}: false"
        for key, flag in (("og_images", og_images), ("develop", develop), ("pdf", pdf))
        if not flag
    ]
    if not disabled:
        return ""
    return "\nextras:\n" + "\n".join(disabled) + "\n"


def _docs_yaml(
    name: str,
    *,
    skin: str,
    get_started_href: str,
    docs_href: str,
    docs_label: str = "Browse docs",
    start_label: str = "Get started",
    mounts_block: str = "",
    og_images: bool = False,
    develop: bool = False,
    pdf: bool = False,
) -> str:
    site_name = json.dumps(name)
    mounts_section = f"\n{mounts_block.rstrip()}\n" if mounts_block.strip() else ""
    return (
        _presentation_block(skin=skin)
        + "\nsite:\n"
        + f"  name: {site_name}\n"
        + "  home:\n"
        + "    cta_primary:\n"
        + f"      label: {start_label}\n"
        + f"      href: {get_started_href}\n"
        + "    cta_secondary:\n"
        + f"      label: {docs_label}\n"
        + f"      href: {docs_href}\n"
        + _extras_block(og_images=og_images, develop=develop, pdf=pdf)
        + mounts_section
    )


def _branding_files(name: str) -> dict[str, str]:
    return {
        "theme/assets/branding/favicon.svg": dedent(
            """\
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
              <rect width="64" height="64" rx="12" fill="#111827"/>
              <path d="M12 16h12q5 0 7 4v30q-3-4-8-4H12zM52 16H40q-5 0-7 4v30q3-4 8-4h11z" fill="#f8fafc"/>
            </svg>
            """
        ),
        "theme/assets/branding/site.webmanifest": (
            f'{{"name":{json.dumps(name)},"short_name":{json.dumps(name)},'
            '"icons":[],"theme_color":"#111827","background_color":"#ffffff",'
            '"display":"standalone"}\n'
        ),
    }


def _friendly_content(name: str) -> dict[str, str]:
    title = "Publish your first guide" if name == "Documentation" else f"Welcome to {name}"
    return {
        "content/_index.md": dedent(
            f"""\
            ---
            title: {json.dumps(title)}
            description: Edit a Markdown page, add a guide, and build a site you can share.
            layout: home
            ---

            # {title}
            """
        ),
        "content/docs/_index.md": dedent(
            """\
            ---
            title: Documentation
            description: From your first edit to a published site.
            weight: 10
            ---

            # Documentation

            - [Get started](/docs/get-started/) — edit your first page while the server runs
            - [Write a guide](/docs/guides/write-a-guide/) — structure topics readers can scan
            - [Front matter](/docs/reference/frontmatter/) — title, description, weight, and layout
            """
        ),
        "content/docs/get-started.md": dedent(
            f"""\
            ---
            title: Get started
            description: Preview an edit and build your site locally.
            weight: 20
            ---

            # Get started

            ## Edit this page

            Run `{DEFAULT_SPEC.run("serve")}` in your project folder and open the
            printed address. Leave the server running while you work.

            1. Open `content/docs/get-started.md` in your editor.
            2. Change this sentence and save. The preview updates automatically.
            3. Edit `content/_index.md` to introduce your own project on the home page.

            ## Build your site

            In a second terminal, check the links and build the static files.

            ```sh
            {DEFAULT_SPEC.run("check")}
            {DEFAULT_SPEC.run("build")}
            ```

            The finished site is in `public/`. To add a page,
            [write a guide](/docs/guides/write-a-guide/).
            """
        ),
        "content/docs/guides/_index.md": dedent(
            """\
            ---
            title: Guides
            description: Add a page to the navigation and link it to other guides.
            weight: 30
            ---

            # Guides

            [Write a guide](/docs/guides/write-a-guide/) walks you through creating
            a Markdown file, previewing its URL, and linking it from another page.
            """
        ),
        "content/docs/guides/write-a-guide.md": dedent(
            """\
            ---
            title: Write a guide
            description: Create a Markdown page that readers can find.
            weight: 50
            ---

            # Write a guide

            ## Create a page

            Save this example as `content/docs/guides/preview.md`.

            ```markdown
            ---
            title: Preview a change
            description: Review a draft.
            weight: 60
            ---

            # Preview a change

            Start the server and edit a line.
            Save and check the preview.
            ```

            ## Link to the guide

            Add `[Preview a change](/docs/guides/preview/)` to
            `content/docs/guides/_index.md`. Open **Guides** in the preview and
            follow the link to check the new page.

            To change where the guide appears in the sidebar, adjust its
            [front matter](/docs/reference/frontmatter/).
            """
        ),
        "content/docs/reference/_index.md": dedent(
            """\
            ---
            title: Reference
            description: Look up the fields that control page titles and order.
            weight: 40
            ---

            # Reference

            See [Front matter](/docs/reference/frontmatter/) for common page fields.
            """
        ),
        "content/docs/reference/frontmatter.md": dedent(
            """\
            ---
            title: Front matter
            description: Set the title, summary, order, and layout of a page.
            weight: 50
            ---

            # Front matter

            Put a YAML block at the very beginning of the Markdown file.
            The two lines of dashes separate the fields from the page body.

            ```yaml
            ---
            title: Preview a change
            description: Review a draft.
            weight: 60
            ---
            ```

            ## Page fields

            - **`title`** names the page in navigation and search results.
            - **`description`** gives readers a short summary before the article.
            - **`weight`** orders sibling pages. Lower numbers appear first.
            - **`layout`** selects a view. For example, `content/_index.md` uses `home`.

            See [Write a guide](/docs/guides/write-a-guide/) for a complete page.
            """
        ),
    }


def _api_portal_files(name: str) -> dict[str, str]:
    return {
        "config/autodoc.yaml": dedent(
            """\
            autodoc:
              python:
                enabled: false
              openapi:
                enabled: true
                output_prefix: api/rest
                display_name: REST API
                specs:
                  - specs/openapi.yaml
            """
        ),
        "specs/openapi.yaml": dedent(
            f"""\
            openapi: 3.1.0
            info:
              title: {json.dumps(f"{name} API")}
              version: 1.0.0
              description: Stable example API for the generated Furatena portal.
            servers:
              - url: https://api.example.com
                description: Production
            paths:
              /widgets:
                get:
                  operationId: listWidgets
                  summary: List widgets
                  description: Return the widgets available to your account.
                  parameters:
                    - in: query
                      name: limit
                      description: Maximum number of widgets to return.
                      schema:
                        type: integer
                        minimum: 1
                        maximum: 100
                        examples: [10, 25, 50]
                  tags: [Widgets]
                  responses:
                    '200':
                      description: Widget collection
                      content:
                        application/json:
                          schema:
                            type: array
                            items:
                              $ref: '#/components/schemas/Widget'
                          examples:
                            sample:
                              value:
                                - id: widget-1
                                  name: Example widget
                post:
                  operationId: createWidget
                  summary: Create a widget
                  tags: [Widgets]
                  requestBody:
                    required: true
                    content:
                      application/json:
                        schema:
                          type: object
                          required: [name]
                          properties:
                            name: {{type: string}}
                  responses:
                    '201':
                      description: Newly created widget
                      content:
                        application/json:
                          schema:
                            $ref: '#/components/schemas/Widget'
              /widgets/{{id}}:
                get:
                  operationId: getWidget
                  summary: Get a widget
                  tags: [Widgets]
                  parameters:
                    - in: path
                      name: id
                      required: true
                      schema: {{type: string}}
                  responses:
                    '200':
                      description: Widget details
                      content:
                        application/json:
                          schema:
                            $ref: '#/components/schemas/Widget'
                    '404':
                      description: Widget not found
            components:
              schemas:
                Widget:
                  type: object
                  required: [id, name]
                  properties:
                    id:
                      type: string
                      description: Unique identifier for this widget.
                      example: widget-1
                    name:
                      type: string
                      description: Display name for this widget.
                      example: Example widget
            """
        ),
        "content/docs/get-started.md": dedent(
            """\
            ---
            title: Get started
            description: Edit a guide and an OpenAPI operation from one repository.
            weight: 20
            ---

            # Get started

            Open the [REST API](/api/rest/) and select **List widgets**.
            Change the limit to see the request update in cURL, Python and JavaScript.
            The local preview sends no request.

            ## Edit the portal

            1. Change a sentence in this guide (`content/docs/get-started.md`)
            2. Edit an operation in `specs/openapi.yaml`

            Save your changes and search for the new wording. The API reference
            and the downloadable Markdown use the same OpenAPI file.
            """
        ),
    }


_MULTI_MOUNT_YAML = dedent(
    """\
    mounts:
      - id: product
        label: Product
        content_root: content/product
        default: true
        extensions: [".md", ".mdx", ".html"]
      - id: sdk
        label: SDK
        content_root: content/sdk
        url_prefix: /sdk
        extensions: [".md", ".rst", ".myst"]
      - id: operations
        label: Operations
        content_root: content/operations
        url_prefix: /operations
        extensions: [".md", ".html"]
    """
)


def _multi_mount_files(name: str) -> dict[str, str]:
    return {
        "content/product/_index.md": dedent(
            f"""\
            ---
            title: Welcome to {name}
            description: Product guides from the default mount.
            layout: home
            ---

            # Welcome to {name}

            Start with the [Product quickstart](/docs/get-started/), then follow the
            [SDK quickstart](/sdk/docs/sdk-quickstart/) and
            [operations runbook](/operations/docs/runbook/).
            """
        ),
        "content/product/docs/_index.md": dedent(
            """\
            ---
            title: Product guides
            description: Adopt and use the product.
            weight: 10
            ---

            # Product guides

            - [Product quickstart](/docs/get-started/) — first successful product workflow
            """
        ),
        "content/product/docs/get-started.md": dedent(
            """\
            ---
            title: Product quickstart
            description: First successful product workflow.
            weight: 20
            ---

            # Product quickstart

            You already ran `fura serve` — this page is proof the default mount works.

            Continue with the [SDK quickstart](/sdk/docs/sdk-quickstart/) or the
            [operations runbook](/operations/docs/runbook/).
            """
        ),
        "content/sdk/_index.md": dedent(
            """\
            ---
            title: SDK documentation
            description: SDK guides from an independent mount.
            ---

            # SDK documentation

            Start with the [SDK quickstart](/sdk/docs/sdk-quickstart/).
            """
        ),
        "content/sdk/docs/sdk-quickstart.md": dedent(
            """\
            ---
            title: SDK quickstart
            description: Install and call the SDK.
            ---

            # SDK quickstart

            This page is owned by the `sdk` mount and publishes below `/sdk/`. Edit
            `content/sdk/docs/sdk-quickstart.md` to reshape it for your product.
            """
        ),
        "content/operations/_index.md": dedent(
            """\
            ---
            title: Operations
            description: Operator guidance from an independent mount.
            ---

            # Operations

            Start with the [service runbook](/operations/docs/runbook/).
            """
        ),
        "content/operations/docs/runbook.md": dedent(
            """\
            ---
            title: Service runbook
            description: Verify and recover the documentation service.
            ---

            # Service runbook

            Run `fura check`, rebuild `frozen/`, and promote `public/` only after
            validation succeeds.
            """
        ),
    }


def _run_init(args: argparse.Namespace) -> CommandResult:
    app_root = Path(args.directory).expanduser().resolve()
    force = args.force
    skin = str(args.skin)
    non_minimal = args.starter != "minimal"
    og_images = bool(getattr(args, "with_og_images", False) or non_minimal)
    develop = bool(getattr(args, "with_develop", False) or non_minimal)
    pdf = bool(getattr(args, "with_pdf", False))

    # A repeat init must not add sample lessons to an existing documentation site.
    tutorial = args.starter == "minimal" and (force or not (app_root / "docs.yaml").exists())
    if args.starter == "multi-mount":
        files = {
            "docs.yaml": _docs_yaml(
                args.name,
                skin=skin,
                get_started_href="/docs/get-started/",
                docs_href="/docs/",
                mounts_block=_MULTI_MOUNT_YAML,
                og_images=og_images,
                develop=develop,
                pdf=pdf,
            ),
            **_multi_mount_files(args.name),
            **_branding_files(args.name),
        }
    else:
        docs_href, docs_label = "/docs/", "Browse docs"
        if tutorial:
            docs_href, docs_label = "/docs/reference/examples/", "Explore examples"
        elif args.starter == "api-portal":
            docs_href, docs_label = "/api/rest/", "Explore API"
        files = {
            "docs.yaml": _docs_yaml(
                args.name,
                skin=skin,
                get_started_href="/docs/get-started/",
                start_label="Edit a guide" if tutorial else "Get started",
                docs_href=docs_href,
                docs_label=docs_label,
                og_images=og_images,
                develop=develop,
                pdf=pdf,
            ),
            **_friendly_content(args.name),
            **_branding_files(args.name),
        }
        if tutorial:
            files.update(tutorial_pages(args.name))
        elif args.starter == "api-portal":
            files.update(_api_portal_files(args.name))

    guide = (
        "content/product/docs/get-started.md"
        if args.starter == "multi-mount"
        else "content/docs/guides/write-a-guide.md"
    )
    destination = (
        "/docs/get-started/" if args.starter == "multi-mount" else "/docs/guides/write-a-guide/"
    )
    files[guide] += f"""
## Count the steps

Compare the printed count with the number of steps in your guide.

{COUNT_EXAMPLE}
"""
    if tutorial:
        files[guide] += """
The two steps are writing the change and previewing it. A reader saved this
section. [Check the bookmark](/docs/guides/check-a-guide/) before you rename it.

Edit this page in `content/docs/guides/write-a-guide.md`.
"""
        files["content/docs/reference/frontmatter.md"] += """
## Try a different order

Open `content/docs/reference/examples.md` and change its weight from 60 to 40.
[Examples you can copy](/docs/reference/examples/) now comes before this page,
which has weight 50. Restore 60 to put it back.
"""
    files["questions.json"] = (
        json.dumps(
            {
                "version": 1,
                "cases": [
                    {
                        "id": "step-count",
                        "question": "Count the steps",
                        "edition": "latest",
                        "targets": [destination + "#count-the-steps"],
                        "source": guide,
                        "example": guide,
                        "required": ["link"],
                        "optional": ["search", "agent", "example"],
                    }
                ],
            },
            indent=2,
        )
        + "\n"
    )
    files.update(_repository_files(args.starter, args.name, skin=skin))
    if tutorial:
        files["README.md"] += """
## Try the starter

Choose **Edit a guide** on the homepage to make a change and find it in search.
**Explore examples** shows the Markdown behind the cards, steps and tabs.
Follow [Make it yours](content/docs/guides/make-it-yours.md) before removing the sample pages.
"""
    files["README.md"] += f"""
## Check your guide

After building, run `{DEFAULT_SPEC.run("evals --questions questions.json --public-dir public")}`.
Rename **Count the steps**, rebuild and check again. Restore the heading
or update the link in `questions.json`. Pages checks this before uploading.

Review every Python example in `{guide}` first. On a trusted checkout,
add `--run-reviewed {guide}` to the check. Change the expected
output from 2 to 3 to see the example fail even when the heading still works.
Restore 2. Code runs with your permissions. CI never opts in automatically.

For browser search install Playwright and Chromium and add `--preview`
with the URL of the running static preview. For agent evidence add
`--reader` with your public MCP reader origin. Static hosting alone has no MCP server.
Move a check from optional to required only when that evidence is available.
"""

    if args.updates != "pinned":
        from furatena.catalog.site_upgrade import POLICY, WORKFLOW, policy_text
        from furatena.catalog.upgrade_workflow import workflow

        if any((app_root / name).exists() for name in (POLICY, WORKFLOW)):
            raise CatalogConfigError(
                "Existing update settings found. Use fura upgrade --enable to change them."
            )
        files[POLICY] = policy_text(args.updates, "github")
        files[WORKFLOW] = workflow()

    written: list[Path] = []
    for rel, body in files.items():
        target = app_root / rel
        if target.exists() and not force:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        written.append(target)

    if not written:
        return CommandResult(
            command=command_name(args),
            ok=True,
            summary="no scaffold files written",
            data={
                "app_root": app_root,
                "written": [],
                "skipped_existing": True,
                "force": bool(force),
                "starter": args.starter,
                "skin": skin,
            },
            terminal_lines=(
                f"no files written — {app_root} already has a Furatena scaffold (use --force)",
            ),
        )
    summary = f"initialized Furatena app at {app_root}"
    return CommandResult(
        command=command_name(args),
        ok=True,
        summary=summary,
        data={
            "app_root": app_root,
            "written": [path.relative_to(app_root) for path in written],
            "count": len(written),
            "force": bool(force),
            "starter": args.starter,
            "skin": skin,
        },
        terminal_lines=(summary, *(f"  {path.relative_to(app_root)}" for path in written)),
    )


def configure(sub: Any) -> None:
    init = sub.add_parser("init", help="Scaffold a standalone Furatena app")
    init.add_argument(
        "directory",
        nargs="?",
        default=".",
        help="Target app directory (default current directory)",
    )
    init.add_argument("--name", default="Documentation", help="Site name")
    init.add_argument(
        "--starter",
        choices=STARTERS,
        default="minimal",
        help="Maintained repository profile (default: minimal)",
    )
    init.add_argument(
        "--skin",
        choices=SKINS,
        default="vanilla",
        type=_skin_argument,
        help="Presentation skin (default: vanilla on Docs; none selects the standalone vanilla layout)",
    )
    init.add_argument(
        "--updates",
        choices=("automatic", "review", "pinned"),
        default="pinned",
        help="Opt into scheduled GitHub update PRs (default: pinned)",
    )
    init.add_argument(
        "--with-og-images",
        action="store_true",
        help="Opt into generated Open Graph social cards in docs.yaml",
    )
    init.add_argument(
        "--with-develop",
        action="store_true",
        help="Opt into the /develop/ catalog export preview pages in docs.yaml",
    )
    init.add_argument(
        "--with-pdf",
        action="store_true",
        help="Opt into PDF export in docs.yaml",
    )
    init.add_argument("--force", action="store_true", help="Overwrite scaffold files")
    init.add_argument("--json", action="store_true", help="Emit the standard command result JSON")
    init.set_defaults(handler=_run_init)


COMMAND = CommandModule("init", configure, CommandCategory.START)
