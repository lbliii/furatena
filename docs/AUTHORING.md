# Authoring Lifecycle

Furatena treats source front matter as the contract for local drafting, private preview, and publication safety. `fura check` validates lifecycle fields directly from source files, including drafts that are not indexed as public catalog nodes.

Author mutation trust boundaries, confirmation requirements, unresolved risks,
and the remote-exposure policy are defined in
[AUTHOR_MUTATION_THREAT_MODEL.md](AUTHOR_MUTATION_THREAT_MODEL.md).
Template and rendered-content trust boundaries are inventoried in
[SAFE_HTML_BOUNDARIES.md](SAFE_HTML_BOUNDARIES.md).

## Write in Studio

For team publishing, [set up a first reviewed release](STUDIO_ONBOARDING.md) with an independent reviewer and a recovery owner.

In the Docs layout, choose **Edit page** in the author bar or **Pages** to search the default source by title, path and visibility. The list shows recent private drafts above saved Markdown pages. Use **Site health** for import and validation issues across sources. A public reader or static export has no author controls.

Choose **New page** and type a title. Check **Page path** below the title and change the suggested address if needed. Press Enter to start writing below the title. If that address is taken, correct the path without retyping the title. Use **Start from an outline** to choose a content profile. Studio saves your work privately as you type. To create a draft file, open **Review**, check the path and choose **Create file**. An existing page opens with its saved visibility.

Click a plain paragraph on an editable page to write in the reading column. Escape returns to reading. Links and text selection retain their usual behavior. **Edit page** and **Pages** open a focused writing column in **Visual**. Select text for formatting controls, open **Formatting** from the toolbar, or press Ctrl/⌘ K to add a link. Studio autosaves privately. Press Ctrl/⌘ S to send the draft immediately. Use the eye icon to preview and the pencil to return. Open **Page options** (•••) for **Split** on wider screens, **Jump to heading**, word count, visibility and the source path.

Under **Page options**, **Body** edits Markdown while preserving page metadata. **Source** includes that metadata. Direct URLs without a view open Source. Use `view=visual` or `view=body` for the other editing modes.

### Answer a reader question

Type an English question such as “How do I start the server?” in quick search or on the search page. The citation opens a passage in the selected edition. Search quotes existing documentation and can decline to give an answer. Ordinary keyword search still works.

When a question goes unanswered, choose **Share question with authors** and confirm the text. Typing and searching alone never create an inbox entry. Keep private details out of questions. Private searches and static exports omit sharing.

Open **Pages → Reader questions**. The most frequently shared questions appear first, with separate counts by edition. Counts reflect submissions, including repeat submissions from the same reader. Choose **Assign to me** to take ownership or **Unassign me** to release it. Studio uses the signed editor identity. Editors sharing a local identity share assignments.

Choose the question to search or use the pencil to start a page. After a correction, **Check answer** replays the question against the current catalog with anonymous access and the original edition. Review the passage and citation before choosing **Mark resolved**. If that answer changes, check again. You can still dismiss an irrelevant question without a citation. A local match does not prove deployment. Use [release verification](STUDIO_REVIEW.md#review-a-release-on-github) to check the live files.

When the configured retrieval feedback collector is enabled and its sink supports reading events, **Public searches** shows up to ten editions with the most zero-result searches in the last seven days. Counts cover recorded public browser searches for this tenant, workspace and site. They exclude private searches, quick suggestions and events missing scope. Sampling and shorter retention reduce the totals. The dashboard never shows raw search event text. Explicitly shared questions appear separately.

To discuss an existing page with another editor, use [Comments in Studio](STUDIO_REVIEW.md#get-feedback-before-applying-a-file).

Author mode stores explicit questions in the private runtime state under `reader-questions`. For a hosted reader, set `FURA_QUESTION_INBOX` on both the reader and the author service to the same service-owned absolute directory outside the site, content and output trees. Use a separate private directory per installation with SQLite locking, and rate-limit `POST /search/questions` at the public gateway. Match the tenant, workspace, site and default mount on both services. A public reader can only submit. The author dashboard and resolution require permission to create pages in the default mount. Pull request previews never collect reader questions.

An inbox holds up to 100 open questions per site. Each record contains the question in plaintext, edition, site scope, random ID, creation time, report count and assigned editor identity. Repeats within an edition collapse into one entry. Entries expire after 30 days and are removed on the next inbox access. Protect the directory and its backups accordingly.

### Organize pages

Drag a page onto a sibling in the documentation sidebar or focus its link and press Alt + Up or Down. Use **Undo** to restore the order. A conflicting change stops the undo. On touch screens, use **Pages → Manage page → Navigation** and the up and down controls.

In **Pages**, choose the pencil beside an individual page to edit its address. Press Enter to move it or Escape to cancel. The original address becomes a redirect. Use **Manage page → Redirects** for additional aliases.

### Insert and edit blocks

Choose **Insert** or type `/` at the start of a paragraph. Search for a block and press Enter, or move through the results with the arrow keys. Escape closes the dialog. Select a paragraph first to use that text in a callout.

| Block | What to enter |
| --- | --- |
| Callout | Choose a style such as Note, Warning or Tip. Supply a message. The title defaults to the style name. |
| Code tabs | Give each tab a unique label, a language such as `bash` or `python` and a snippet. Add tabs or move them left and right. At least two tabs are required. |
| Image | Choose an existing site image or supply a path or HTTPS address. Describe the image for readers using assistive technology. The editor previews supported local paths. Remote images remain unloaded while writing. |
| Table | Enter column headings and values. Click a cell to edit the table. Tab advances to the next cell. Enter moves down. Use the row and column controls to insert or remove cells beside the selection. |
| Code block | Paste code and optionally name its language. |
| Heading or list | Apply a section heading, bullet list or numbered list to the current paragraph. |
| Link | Provide a destination and text. Place the cursor in an existing link to change or remove it. |

Hover over a block, tab to it or use its **•••** button on touch screens. Choose **Edit**, **Move up**, **Move down**, **Duplicate** or **Remove**. **Undo** and **Redo** under **Aa** work across prose and block edits in the open visual document. Component dialogs keep changes local until you choose Insert or Apply changes.

Drag the grip beside a paragraph, heading, list or component to move it in one step. With the caret in a block, press **Alt + ↑** or **Alt + ↓**. For tables, use **Ctrl/⌘ + Enter** to apply the grid in one undoable step. The grid supports rectangular Markdown tables up to 100 rows including the header and 20 columns. Cell values retain inline Markdown and column alignment. Other tables open in Source.

Paste or drop a screenshot in the visual editor, or choose **Image → Choose image file**. Preview the pixels locally and enter a description. **Add public image** writes the asset to the public library immediately, even for a private draft. Cancel before confirming to keep the image private. The **Site images** icon beside the URL opens a thumbnail picker. Reuse an asset there, even after undoing an insertion or removing its image block. Applying and publishing the page are separate actions.

The import requires publisher access on a writable filesystem site. Choose a still PNG, JPEG or WebP up to 3 MB and 4096 pixels per side. Studio strips metadata, converts to PNG (up to 8 MB), and reuses matching pixels. Include the new file from `theme/assets/imported-images/` with your Markdown when sharing the project. Managed read-only sites can still use existing site images and URLs.

Visual mode uses the author server to parse the body. It keeps untouched source blocks and their original Markdown. Unfamiliar directives, nested structures and raw HTML stay in labeled **Source block** panels. Choose **Edit source** to select the corresponding Markdown. For a draft over 512 KiB or a failed conversion, continue in Body or Source. Without JavaScript, use the source form.

Opening **Preview** or **Split** turns on **Live preview** and sends draft Markdown to the current author server for rendering. This does not write a file, start a review or deploy anything. To see the saved version, clear **Live preview**. On a phone, find it in **Page options** (•••) while previewing.

In **Preview** or **Split**, follow a web link to check its destination in a new tab. Close that tab to return to the draft. A link like `#setup` jumps to the matching heading inside the preview. Relative paths start at the page’s reader address. Links in the Visual editor stay inactive so you can edit their text.

Use [review](STUDIO_REVIEW.md) to submit the file or the current draft.

### Edit one section

On a page, hover over a heading or focus its **Edit section** link. Touch screens show the link directly. Select words in a paragraph first to focus a unique matching phrase. Studio opens the heading and its subsections in one column. Choose **Edit whole page** to expand the section. Expanding keeps the same draft. On narrow phones, **Preview** moves into **Page options** while editing a section. After saving, press Escape or choose **Page options → Back to section** to return.

Only unique top-level Markdown headings with verified source positions get links. If the file changed before Studio opened, use **Jump to heading** in the full editor. The normal revision check still protects the entire file when applying changes.

### Recover interrupted work

With JavaScript enabled, Studio sends the full Markdown to the author server after a pause or during continuous typing. Before leaving, wait for **Private draft saved**. The file stays unchanged until you confirm in **Review**. If autosave fails, keep the tab open and use **Retry autosave** or copy your work elsewhere.

Search **Pages** by title or path and choose **Resume** under **Private drafts**, even before you create a file. With session storage available, the same tab remembers the editing mode, selection and scroll position for that draft revision.

If Studio offers **Compare**, check the copies before choosing **Restore**. When the file has changed, copy your edits into the latest version manually. **Pages → Recover drafts** lists all your private copies, including older ones.

Open **Review** to discard your private draft or select **Update file** to apply it. Applying to an existing public page updates the public source. Creating a new file gives it draft visibility. Wait for **Draft file saved**. To inspect a draft’s publication preview, choose **Review publishing**. Use **Back to changes** to return to the file actions. Review submission and visibility changes each require a separate action. Without JavaScript, use the explicit source form instead of autosave.

Recovery uses private server state in `studio-recovery` under the runtime state root. Use durable storage outside the content tree and public output. Protect this directory and its backups like the source files. Copies are plaintext, limited to 512 KiB each and 40 active copies per writer and site. They expire after seven days of inactivity and are removed on the next recovery request. Local copies belong to the signed browser session. Losing the session or restarting a local server with an ephemeral secret prevents access. A verified gateway identity can retrieve copies across sessions on the same site and state store. Access is checked again on retrieval.

### Release related pages together

In **Pages → Releases**, select saved drafts or your own pending edits to public pages. A new page needs a draft file first. Studio uses one matching private copy per page. Resolve competing copies in **Recover drafts** before continuing. Publishers can group up to 20 Markdown pages under `/docs/` on the default filesystem mount, up to 512 KiB each and 2 MiB total.

On a configured private GitHub repository, a publisher can also [submit the selected pages for a single review](STUDIO_REVIEW.md#review-a-release-on-github) and verify delivery together. Include saved pages when their order or old addresses changed.

Choose **Review changes**. Expand a page to inspect its website, search and AI changes. An internal page link must resolve in the proposed public catalog. Include the linked draft in the group or correct the link. Studio flags unknown heading links, expired pages and `reviewed_at` dates older than 180 days for review. These warnings allow publication.

**Preview site** opens a read-only copy. Switch between the selected pages, follow article links or try phone width. Scripts and forms are disabled. **Apply locally** updates the selected files. Readers see the changes after deployment. Studio clears matching private edits and keeps newer copies. A changed source or copy requires a fresh review. Git review and deployment remain separate.

To undo, open **Releases → History**, expand a local group, choose **Restore previous files** and confirm with **Restore files**. This leaves the live site alone. Every file must still match the published revision. Studio restores the previous source files together. The last 20 releases are available for up to seven days to the same signed local session or verified gateway identity. Protect the plaintext rollback copies in private runtime state as you would the original files.

## One source per route

A file such as `setup.md` and a section index such as `setup/_index.md`
both map to `/setup/`. If the index declares `section_root: true`, it owns the
route. Furatena warns and skips the sibling file, including its metadata and
aliases. Move any material you want to keep into the index or a separate page.
Other ambiguous source pairs fail publication. Use distinct file names that
remain unique on case-insensitive filesystems and avoid assigning both the
home page and `/index/` to the same frozen file.

## Executable examples

The Docs reader offers **Run** for standalone Python examples that print a
result. Include the inputs and call any function you define. The publisher
checks syntax, names and imports without executing the code. Test each example
in the reader before publishing. Readers can still edit and copy a bare
`return`, a handler without a call or a snippet that needs your project.
Editing a snippet lets the reader run the draft.

The default runtime is MicroPython. Use built-ins or simple modules such as
`math` and `json`. For project packages, bundle CPython and the dependencies
as described below. JavaScript can use `await` and `console.log`. Examples run
without a DOM or remote services. JSON fences have a Validate action. Shell
commands remain copyable text.

```python
print([n * n for n in range(5)])
```

Use the pencil to edit an example inline or expand it to edit a copy. Choosing a supported language in a guide or API example saves the language preference in the browser for other examples. In an API portal with a sandbox, select **Sandbox** and choose **Run** to start a session with sample data. The local preview sends no request.

Run an example inline or in the expanded editor. Use **Run** or **Ctrl/⌘ + Enter** to execute
the current draft. Switching examples preserves drafts until the dialog closes.
Stop discards the worker. A run has a four-second execution budget and capped
console output. Code is never run during publication or on page load.

The reader loads the packaged runtime from `docs-theme/local/examples/`.
Keep these assets together when publishing. The runner uses an opaque sandboxed
frame and a disposable worker with network access restricted by its own content
security policy. Hosting policies that disallow frames or workers can disable
execution. Review examples before running them and keep credentials out of
example code. The Python runtime comes from the base module and WebAssembly
binary of `@micropython/micropython-webassembly-pyscript` version 1.29.0-6.
The packaged module includes the upstream license.

### Run Python with project packages

For a site that needs imports, unpack the `pyodide@314.0.8` npm distribution
and collect the public pure Python wheels for your project and all its
runtime dependencies. Use the versions from your lockfile. From the site
root, prepare a bundle before running `fura build`.

```sh
python -m furatena.catalog.example_runtime --runtime ./package \
  --output example-python ./wheels/*.whl
```

A bundle with `kida-templates==0.16.1` and `rosettes==0.2.1` runs this example.

```python
from kida import Environment
from rosettes import tokenize

text = Environment().from_string("{{ value }}").render(value=42)
print([(token.type.name, token.value) for token in tokenize(text, "json")])
```

Interactive Python sessions beginning with `>>> ` run in order. The reader
uses Python's doctest parser to extract the inputs, including multiline
continuations. It displays actual output and ignores recorded output.
For examples that assume an existing object, add `--setup examples/setup.py`
when preparing the bundle. The public setup runs once per transcript, in the
same fresh interpreter, only when a reader clicks Run. A script with no
prompts runs independently. For example, this setup supplies `env` for Kida
method examples.

```python
from kida import Environment
env = Environment()
```

Every file in the wheels is published. Only include code and data you intend
to redistribute, including required license notices. The command takes
explicit `-none-any.whl` files. It does not install packages, resolve
dependencies or execute the supplied code. Native extensions, installation
hooks, files requiring wheel relocation and overlapping files are unsupported.
Use packages compatible with CPython 3.14 on WebAssembly.

The reader loads CPython and the project archive only when a reader runs
Python (about 14 MB before HTTP compression for the example above). Each run
gets a new interpreter. Startup has a separate 20-second deadline after the
assets load. Keep the generated directory intact. To upgrade, prepare a new
directory and replace the old bundle before rebuilding. Remove the bundle
from the site root to return to MicroPython.

## Tab panels

Place each `tab-item` directly inside a `tabs` or `tab-set` group. To nest
panels, put a complete group inside the outer item. A misplaced inner item
keeps its visible body in the containing panel. Text between items falls
back to ordinary content in source order. Disabled bodies remain hidden.

## Reference sections and request examples

The docs presentation selects a reader for each generated reference. Use
[`reference_layout` in section or page front matter](../content/furatena/docs/authoring/markdown.md#reference-layouts)
to change the reading layout. The CLI builder composes a shell command locally
and keeps serving modes mutually exclusive. The Python reader links to generated
symbol anchors and previews fields of linked classes in the same module.

The API explorer illustrates the first documented JSON success response.
It expands one level of object properties and array items, resolves local
schema references and skips write-only fields. The example uses placeholders
for missing values. Document short, public query values with OpenAPI
`example`, named `examples` or JSON Schema `examples` to offer presets.
Selecting a preset edits the request without sending it.

The OpenAPI reader and
[guide snippets](../content/furatena/docs/authoring/directives.md#embed-an-api-request)
use the same operation and playground policy. Markdown and text downloads keep
the authored examples. Refresh frozen and static outputs after upgrading.

## Python API pages

The Python autodoc settings in `config/autodoc.yaml` apply to every part of a
module path. By default a private package such as `_internal` and all its
descendants stay out of the API index and generated pages. Set
`autodoc.python.include_private` to `true` to include underscore-prefixed
names. Names like `__main__` use `include_special` independently.
A package's `__init__.py` documents the package itself.

Run `fura build --full` to replace an old export. Explicitly pinned frozen
catalogs keep their original contents until you rebuild them.

## Compact cards, steps and tabs

Furatena 0.2.0 requires Patitas 0.5.0 or later. Its native handlers support
compact groups and explicit child directives. Check a new page with `fura check --content-only`
before exporting it.

```markdown
:::{cards}
- [Install](/docs/install/) {icon=book badge=Core description="Choose a package manager"}
  Read the **guide**.
- [Deploy](/docs/deploy/)
  Publish the finished site.
:::

::::{steps}
### Create a project

Choose an empty folder.

### Choose a runtime

:::{tabs}
#### Local

Run the preview on your machine.

#### Hosted

Open the preview URL.
:::
::::{/steps}
```

Use `description="…"` for a card subtitle. An indented paragraph is the
body. Search includes both and separates neighboring cards. Keep explicit
children when a card has no link or a tab needs its own options.

The first heading sets the item level. Peer headings start new items.
Deeper headings, lists, callouts and code fences stay inside the current
item. Close the group before a warning that applies to the entire procedure.
Keep one style per group. Ordinary Markdown outside these groups is unchanged.

## Fields

- `draft`: boolean. Draft pages are private author-mode work and are excluded from public catalog output.
- `visibility`: one of `public`, `private`, `internal`, `draft`, `unlisted`, or `archived`.
- `published_at`: ISO date or datetime for public lifecycle-managed pages.
- `updated_at`: ISO date or datetime for the latest source update.
- `owner`: person, team, or service responsible for the page.
- `reviewers`: string or list of reviewers for publication.
- `expires_at`: optional ISO date or datetime for time-bound content.
- `archived_at`: optional ISO date or datetime for archived content.
- `access`: optional RBAC policy for roles, teams, or admin-only pages. See
  [RBAC.md](RBAC.md).

## States

- Draft: `draft: true` or `visibility: draft`.
- Private preview: `visibility: private` or `visibility: internal`.
- Unlisted: `visibility: unlisted`, available to explicit author/private reads but excluded from public indexes.
- Public: `visibility: public` with `published_at`.
- Archived: `visibility: archived` or `archived_at`.

Pages with no lifecycle fields remain public by legacy default. To opt into lifecycle enforcement for public pages, set `visibility: public` and `published_at`.

## Submit for review

Open **Review** on a saved Studio page to submit it before a publication plan is approved. Choose an in-process review or send one saved Markdown page to a GitHub draft PR. Check the committed revision, require an independent reviewer on GitHub and verify deployment separately. See [Studio submit for review](STUDIO_REVIEW.md).

## Safety Checks

`fura check` reports lifecycle errors when:

- `visibility` is outside the allowed set.
- Date fields are not ISO dates or datetimes.
- Draft pages set `visibility: public`.
- Draft, private, internal, unlisted, or archived pages set `published_at`.
- Archived pages set `visibility: public`.
- Public source links to a draft, private, internal, or archived target.
- `reviewers` is neither a string nor a list.

`fura check` reports warnings when:

- Lifecycle-managed public pages omit `published_at`.
- `owner` is present but empty.
- A public source page has no frozen HTML page or changed after its frozen page was written.

These checks run before static export and before agent workflows rely on catalog sidecars, so draft/private content remains blocked from public publishing by default.

Pages with `access.roles`, `access.teams`, or `access.admin_only` are treated as
non-public for default public outputs even when their lifecycle visibility is
`public`. This prevents team and admin-only pages from leaking into search,
frozen exports, or agent retrieval while the broader permission-aware output
filters are applied.

`fura check --deploy` treats stale public output as an error. Refresh the public output with `fura build --full` before deploying.

`fura build` fails when lifecycle errors are present. Use `--allow-lifecycle-errors` only for local debugging or intentionally unsafe previews; publishing workflows should not set it.

Author-mode JSON routes such as `/catalog.json`, `/search.json`, `/catalog/retrieve`, and `/llms.txt` exclude non-public pages by default. Add `include_private=1` only for trusted local authoring tools; results remain constrained by the server-signed subject's role, team, and mount policy.

## Validation snapshots

Author chrome, the author dashboard, page status JSON, and MCP validation reports read
one immutable validation snapshot for the current catalog generation and
docs/theme/template fingerprint. Ordinary page and status requests reuse that snapshot.
A successful content reindex increments the catalog generation and publishes fresh
content diagnostics; template changes invalidate the configuration-dependent portion.
Publication is serialized so concurrent free-threaded requests cannot publish duplicate
or mixed-generation results.

`GET /docs/_author/page.json?slug=docs/page` reads the current snapshot. Add
`validate=1` to force a complete refresh. The author dashboard supports the same query,
and the MCP `author_validate` tool always forces a refresh because it is an explicit
validation action. Reports include `catalog_generation` and
`configuration_fingerprint` so callers can verify that browser, dashboard, and MCP
results describe the same state. `fura check` remains an explicit fresh CLI check and
uses the same content/configuration check functions.

## Browser state and actions

Every author page renders one server-owned state-and-action surface. It keeps four
planes independent so a public source is never presented as merged, built, or deployed
unless the corresponding service supplied that exact record:

- **Lifecycle** reports source visibility and the exact `source_revision`.
- **Repository** reports a commit or review identity when a Git provider is connected.
- **Artifact** reports a plan-bound artifact digest and verification freshness.
- **Deployment** reports the serving deployment identity and health freshness.

Unavailable repository, artifact, or deployment services render as unavailable with a
recovery explanation; the browser does not infer success from lifecycle state. When a
publication integration is connected, its immutable read projection may add exact plan,
commit, artifact, and deployment identities. Provider explanations are plain text and
provider action links must stay on the local server origin.

The workflow lists validation, public-output inspection, lifecycle dry run, approval,
source transition, Git review, build, promotion, serving verification, and rollback as
separate effects. Disabled controls include the server-supplied blocker and recovery
action. Lifecycle changes use a two-step disclosure and confirmation form, remain usable
without JavaScript, and state explicitly that changing source metadata does not commit,
build, or deploy. The server reauthorizes every request; hiding or enabling a control in
HTML never grants authority. Public-output inspection requires the same publisher policy
as the endpoint because it can disclose publication impact for non-public source.

Dry runs and public-output inspection return an exact diff without writing source or
reindexing the catalog. htmx validation and transition responses replace the same chrome;
conflicts retain HTTP `409`, validation or confirmation failures retain `422`, and the
returned recovery region receives focus. The normal form submission path retains those
server decisions when JavaScript is absent. Live-update connection state is announced as
connecting, connected, polling, or reconnecting without creating a second SSE owner.

## CLI Lifecycle Commands

`fura author` exposes deterministic local source operations:

```bash
fura author new docs/new-page --title "New page" --dry-run --json
fura author new docs/new-page --title "New page" --yes --json
fura author status docs/new-page --json
fura author validate docs/new-page --json
fura author edit docs/new-page --old-text "Draft" --new-text "Reviewed draft" --dry-run --json
fura author edit docs/new-page --old-text "Draft" --new-text "Reviewed draft" --yes --json
fura author draft docs/new-page --dry-run --json
fura author publish docs/new-page --yes --json
fura author unpublish docs/new-page --yes --json
fura author archive docs/new-page --yes --json
```

Mutating commands require either `--dry-run` or `--yes`. `fura author validate` is read-only and reports target-scoped content and lifecycle diagnostics with validation exit code `2` on failure. `fura author edit` applies an exact source span replacement, so agents should run `status` or `author_read_source` first and pass the precise `--old-text` value they intend to replace. JSON responses include an operation id, target path, mount id, previous and resulting visibility, changed files, diagnostics, diff preview, and next actions. Lifecycle transitions also include `publication_impact`, which reports whether public output inclusion changes and whether navigation, search, export, and agent retrieval surfaces are affected before any write occurs. Transitions clear incompatible lifecycle timestamps when changing states, such as removing `archived_at` before publishing or drafting an archived page.

## Browser Mutation Security

Browser authoring uses signed Chirp sessions and session-backed CSRF tokens.
Lifecycle changes and studio saves are POST-only. The author forms render a
hidden CSRF field for ordinary browser submission, while the shell copies the
same token into the `X-CSRF-Token` header for htmx requests. A missing or
invalid token returns `403` without changing source.

Authorization is evaluated after CSRF validation and before source access. A
contributor can create, edit, and draft; a publisher can also publish and
unpublish; only an admin can archive. Browser identity is read from the signed
session, and submitted form fields cannot select an actor or role. See
[RBAC.md](RBAC.md#author-mutation-matrix) for the shared browser, CLI, and MCP
matrix.

## Source Revision Preconditions

Source reads and status responses return a strong `sha256:<hex>`
`source_revision`. Every write to an existing source file must send that value:
the browser studio and lifecycle forms do this automatically, CLI edit and
lifecycle commands use `--source-revision`, and MCP edit/lifecycle tools use
`source_revision` from `author_read_source`.

Furatena rereads the file immediately before replacement. A missing or stale
revision returns `fura.author.conflict`, includes the current revision, and
leaves the newer source unchanged. Reread the source, merge both the intended
span and any unrelated concurrent edits, then retry with the current revision.
Dry runs remain non-mutating and return the revision to use for a later write.

Successful lifecycle forms use Chirp `FormAction` semantics: htmx receives the
updated author-chrome fragment, and a browser without JavaScript receives a
`303` redirect to the affected page. Failed htmx submissions retain their
`409` or `422` status while returning the same inline recovery fragment. GET
requests to the transition endpoint return `405` and cannot mutate lifecycle
state.

Local development uses an ephemeral signing secret, so author sessions reset
when the process restarts. Set `FURA_SESSION_SECRET` (or
`CHIRP_SECRET_KEY`) to a stable random value for staging or production and set
`FURA_ENV=staging` or `FURA_ENV=production` to enable the corresponding Chirp
cookie-security posture. Furatena refuses a staging or production app without a
configured secret.

## MCP Authoring Tools

Local agents can use `fura mcp --include-private` for source-aware authoring. Authoring tools are disabled unless the MCP session explicitly includes private content.

- `author_create_draft` creates a draft source file and defaults to dry-run.
- `author_read_source` reads source for review and edit planning.
- `author_propose_edit` returns an exact-text edit diff without writing.
- `author_apply_edit` writes an exact-text edit only when `confirmed: true` and `dry_run: false`.
- `author_validate` returns structured validation diagnostics.
- `author_publish`, `author_unpublish`, and `author_archive` change lifecycle state and default to dry-run.
- `author_inspect_publication_impact` reports lifecycle state, validation, stale impact, and every revision-bound public projection without changing source or delivery state.

Every authoring tool response includes audit metadata with actor, command, target path, previous state, resulting state, diagnostics, dry-run state, and confirmation state.
