# @@NAME@@

Furatena `@@STARTER@@` starter pinned to `@@DEPENDENCY@@`.

**Audience:** @@AUDIENCE@@

## Preview, edit, and build

<!-- fura:commands starter-quickstart -->
```sh
uv run fura serve
```

Open the printed URL and edit a page under `content/`.

Build the static site into `public/`:

```sh
uv run fura build
```
<!-- /fura:commands -->

## Recover and get help

If Studio says **Draft not saved**, keep the tab open and choose **Retry autosave**.
Wait for **Private draft saved**. Use **Review** to update the Markdown file.
For a failed build, correct the named file or restore the last working
`docs.yaml`, then rerun `uv run fura build --full`. Keep the previous release
outside `public/`. If a deployment fails, restore that release on your host
and check a bookmarked heading and search before trying again.

Run `uv run --quiet python -m furatena.project.starter_info` for a local report.
Review the JSON before copying it into [starter feedback](https://github.com/lbliii/furatena/issues/new?template=starter.yml).
Keep logs, repository URLs, credentials and private text out of public issues.
[Report security concerns privately](https://github.com/lbliii/furatena/security/policy).

## Publish

Commit the project and push it to GitHub. The workflow in
`.github/workflows/docs.yml` builds every push and pull request, and publishes
the default branch to GitHub Pages.

The first time, open **Settings → Pages** and set **Source** to **GitHub Actions**.
The deploy job prints the site URL.

The workflow derives the public URL from the repository. For a custom domain, set
the `FURA_BASE_URL` repository variable.

The build checks public link previews automatically. Keep the generated `og/`
images in `public/`. The `frozen/` directory holds the portable catalog and
agent sidecars.

## Check what an agent can read

After a public GitHub Pages deployment, open **Actions → docs → agent-score**.
The job checks up to six published pages and saves the findings in the
`agent-readiness` artifact. It runs separately from publication. No API key
is needed. Set the repository variable `FURA_AGENT_SCORE` to `off` to skip it.
Private repositories skip this job.

## Updates

Run `uvx --isolated --refresh --python @@UV_PYTHON@@ --from furatena fura upgrade --enable` to opt in.
Commit the generated files. GitHub checks daily and opens a PR with
light and dark previews. Allow Actions to create PRs. Set a repository
secret named `FURA_UPGRADE_TOKEN` with repository contents and pull
request write access to allow compatible patch merges and trigger
your normal deployment. Otherwise, review and merge updates yourself.
Use `--enable review` for manual approval, or `--disable` to pause.
@@THEME_NOTE@@