# Furatena roadmap

Furatena serves live documentation, authoring tools, frozen previews and static sites from one catalog. Sites should own their presentation in Kida, HTML and CSS, and the browser runtime upgrade should preserve navigation and live editing. Choose work from the live issue hierarchy; a ready leaf should have a caller, an observable outcome and a focused check. [Issue backlog](https://github.com/lbliii/furatena/issues) · [Runtime and presentation saga](https://github.com/lbliii/furatena/issues/321)

## Runtime and presentation

| Surface | Shipped proof and next decision |
| --- | --- |
| Built-in site | Marketing, the shared shell, and content directives use Furatena-owned Kida, HTML and CSS. Clean wheel and source installs render and export without Chirp UI. A rebuilt custom theme that imports `chirpui/` must declare `chirp-ui` or install `furatena[legacy-ui]`. Furatena discovers it automatically. [Marketing](https://github.com/lbliii/furatena/pull/622) · [Shell](https://github.com/lbliii/furatena/pull/643) · [Reader and legacy compatibility](https://github.com/lbliii/furatena/pull/646) |
| Browser runtime | The default stays on self-hosted htmx 2.0.10. The opt-in 4.0.2 replay covers boosted and fragment requests, URL and title history, one author reload with preserved editing state, and subpath exports. Chirp 0.11.0 is published on PyPI. Furatena’s dependency update and published-wheel replay are tracked in [#652](https://github.com/lbliii/furatena/pull/652). Default promotion still requires the upstream GA gate and an updated pinned downstream canary. [Rollback](HTMX2_ROLLBACK.md) · [Candidate and activation](HTMX4_CANDIDATE.md) · [Promotion issue](https://github.com/lbliii/furatena/issues/626) |
| Print and PDF | The physical PDF matrix covers live and frozen/static sites, paper sizes, grayscale, disclosure content and external link annotations. Retain the hosted artifact with its tested revision when updating the baseline. [Print proof](https://github.com/lbliii/furatena/pull/648) |
| Catalog boundaries | A fresh process can import catalog models without loading the app and CLI. An export that fails during setup restores the caller’s environment for the next site. Both behaviors have regression tests. [Import boundary](https://github.com/lbliii/furatena/pull/637) · [Export recovery](https://github.com/lbliii/furatena/pull/639) |

## CI priorities

Fast validation, the public-safety lane and the event gate now have recorded draft and ready runs. Use the impact manifest for lane ownership. Compare the routed jobs against the same workload before changing the required checks. The target is at least 60% lower comparable runner usage. Check protection changes separately after the existing and replacement checks have both produced green results. [CI guide](CI.md) · [Routing](https://github.com/lbliii/furatena/issues/589) · [Measurement and cutover](https://github.com/lbliii/furatena/issues/590)

## Federation and deployment

- Shard publication and remote composition have repository-level proof. The pilot still needs an external tag-push receipt, an independent download with the recorded digest, and a zero-local-content hub composed from that artifact. [Publisher](https://github.com/lbliii/furatena/issues/360) · [Remote mounts](https://github.com/lbliii/furatena/issues/361)
- Federated search met its measured scale criteria at eight and 100 mounts across four editions. Discovery follows the public hub index to a mount index and a Markdown document. The index can be read before a remote catalog loads, and protected mounts stay out of the public index. [Search measurements](PERFORMANCE.md#federated-shard-search-profile) · [Discovery](https://github.com/lbliii/furatena/issues/364)
- Hosted lifecycle and downstream canary work depends on public Chirp contracts. The contributor-factory guide records the required HTTP, browser and installed-site evidence. [Upstream dependencies](https://github.com/lbliii/furatena/issues/623) · [Contributor workflow](https://github.com/lbliii/furatena/pull/631)
- Use the public MIT repository and PyPI package for the Railway template. Clean-account deployment and rollback still require an operator receipt. Private images remain an optional operating profile. [Distribution decision](OSS_DISTRIBUTION_DECISION.md) · [Railway epic](https://github.com/lbliii/furatena/issues/452)
- Revisit hosted preview identity and organization content packs when an adopter needs them and the corresponding access or bootstrap contract has an owner. [Preview identity](https://github.com/lbliii/furatena/issues/512) · [Content packs](https://github.com/lbliii/furatena/issues/605)

The original 29 delivery waves are preserved in the [delivery history](ROADMAP_HISTORY.md).
