# Furatena roadmap

Furatena serves live documentation, authoring tools, frozen previews and static sites from one catalog. Sites should own their presentation in Kida, HTML and CSS, and the browser runtime upgrade should preserve navigation and live editing. Choose work from the live issue hierarchy; a ready leaf should have a caller, an observable outcome and a focused check. [Issue backlog](https://github.com/lbliii/furatena/issues) · [Runtime and presentation saga](https://github.com/lbliii/furatena/issues/321)

## Next changes

| Change | Evidence to land it |
| --- | --- |
| Finish the marketing pilot. | Install the candidate distribution in an empty environment and render home and marketing pages without project templates. Verify their Kida component markup, stylesheet delivery, Lagoon overrides, and a static export under a base path. [Marketing PR](https://github.com/lbliii/furatena/pull/622) |
| Establish the htmx rollback. | AppConfig currently declares 2.0.10 while the vendored core reports 2.0.4. Align the served bytes, core and extension versions, then exercise a plain GET, a boosted link and one live author update. [Rollback task](https://github.com/lbliii/furatena/issues/625) |
| Repair static-export cleanup. | Fail renderer setup through the public export API. With both pre-existing and absent environment values, verify the next export uses its own URL and base path. [Export recovery](https://github.com/lbliii/furatena/issues/629) |
| Reduce model import cost. | In a fresh free-threaded process, importing catalog models currently loads the application and CLI. Preserve public imports and verify that both real entry points still run. [Import boundary](https://github.com/lbliii/furatena/issues/630) |

## Stable htmx and the shared shell

Test 4.0.2 as an opt-in with a compatible, installable Chirp, Kida and Pounce stack. Pin the self-hosted core, compatibility, SSE and preload extensions together. A boosted link with `hx-select` requests a full document; pair it with a targeted action that requests a fragment. Assert the visible heading, title, URL and outlet after clicking and using Back. During author invalidation, assert one subscription and reload, and preserve the editor’s draft, focus and selection. Exercise the same release in frozen preview and a static site below a subpath. Promote after proving both that candidate and the rollback on matching assets. [Stable candidate](https://github.com/lbliii/furatena/issues/626) · [Historical beta5 results](HTMX4_PREVIEW.md)

After the marketing pilot, migrate the shared shell and then the content directives. Preserve sparse site overrides, native links and GET search in vanilla, keyboard controls, and print/PDF output. Retire the Chirp UI registration and asset copy when supported consumers can render without them. [Shell](https://github.com/lbliii/furatena/issues/627) · [Directives](https://github.com/lbliii/furatena/issues/628) · [Print and PDF](https://github.com/lbliii/furatena/issues/429)

## Work with existing evidence

- Reconcile shard publishing, remote mounts, federated search and discovery with the code and release receipts. For publishing, check the external tag-push receipt. For remote mounts, check pilot composition. Search already has measurements for eight and 100 mounts across four editions. Confirm which acceptance criteria each result covers before scheduling more implementation. [Publishing](https://github.com/lbliii/furatena/issues/360) · [Remote mounts](https://github.com/lbliii/furatena/issues/361) · [Search](https://github.com/lbliii/furatena/issues/363) · [Discovery](https://github.com/lbliii/furatena/issues/364) · [Performance evidence](PERFORMANCE.md)
- Keep lifecycle and canary work blocked on the supported Chirp contracts. The contributor-factory change defines how an independent reviewer checks HTTP, browser and installed-site claims. [Upstream dependencies](https://github.com/lbliii/furatena/issues/623) · [Contributor workflow](https://github.com/lbliii/furatena/pull/631)
- Use the public MIT source and PyPI package path for the hosted Railway template. Verify clean-account deployment and rollback for the chosen distribution. Private images are an optional operating profile. [Distribution decision](OSS_DISTRIBUTION_DECISION.md) · [Railway epic](https://github.com/lbliii/furatena/issues/452)
- Revisit hosted preview identity and organization content packs when an adopter needs them and the corresponding access or bootstrap contract has an owner. [Preview identity](https://github.com/lbliii/furatena/issues/512) · [Content packs](https://github.com/lbliii/furatena/issues/605)

The original 29 delivery waves are preserved in the [delivery history](ROADMAP_HISTORY.md).
