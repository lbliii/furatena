# htmx 4 preview compatibility report

**Historical beta5 evaluation.** This report preserves the browser behavior observed for #328. For stable 4.0.2, follow the [rollback baseline](https://github.com/lbliii/furatena/issues/625) and [candidate acceptance tests](https://github.com/lbliii/furatena/issues/626). A link using `hx-select` can request a full document even when it swaps into a nested target. Test the selected content and a separate fragment action against the [stable header contract](https://four.htmx.org/reference/headers/HX-Request-Type).

Issue #328 evaluates htmx 4 without changing Furatena's default browser
runtime. The result was **no-go for making htmx 4 the default**. The original
evaluation identified three browser-contract blockers. The pinned lane remains
in CI to verify subsequent fixes.

The compatibility assumptions follow the official [htmx 4 documentation](https://four.htmx.org/docs/)
for the pinned beta rather than the stable htmx 2 behavior.

## Reversible preview

The beta5 evaluation used this selector:

```console
FURA_HTMX_PREVIEW=4.0.0-beta5 make ci-browser-htmx4-preview
```

The current default is htmx 4.0.2. Set `FURA_HTMX_PREVIEW=2.0.10` to use the
vendored htmx 2.0.10 bundle. The current
[htmx 4.0.2 guide](HTMX4_CANDIDATE.md) describes that default and the rollback.

The preview uses Chirp's `4-preview` provisioning tier and mirrors its exact
beta5 core, htmx-2-compat, and SSE hashes locally. Furatena adds the matching
beta5 preload extension because hover prefetch is part of the app shell:

| Asset | SHA-256 | Bytes | gzip bytes |
| --- | --- | ---: | ---: |
| htmx core | `192d2d425dda6834bd15973a10f55940cea217a3a840f3f819ffd16063be9a68` | 35,985 | 12,824 |
| htmx-2-compat | `7d7fe881d6ae6d4e661b0113e8504bb15acfc1dc1970f07db109bb20c432e53d` | 1,728 | 654 |
| SSE | `fcc844a52779d8450c1c4796feea8d038943f908b9ee974322c276230e6c86cc` | 5,444 | 2,148 |
| preload | `7b08d98f0e2c6981293fc219c68f634caad230dec99dc43c1c74bf1d91534dc5` | 1,678 | 843 |

The four scripts total 44,835 bytes raw and approximately 16,469 bytes gzip.
They are served from `/docs-vendor`, so the preview adds no CDN origin and no
new `script-src` requirement. Chirp's preview policy is emitted as htmx config
metadata before the scripts.

## Browser evidence

The Playwright lane exercises a full page load, hover preload, boosted and
targeted navigation, OOB metadata, history restoration, targeted search, a 404
response, native v4 SSE invalidation, and focus behavior.

| Contract | beta5 result |
| --- | --- |
| Full document load | Pass |
| Hover preload | Pass with `hx-preload` |
| Boosted target content and URL | Pass |
| Targeted search and pushed query URL | Pass |
| History back/refetch | Pass |
| 404 lifecycle and body swap | Pass under the explicit preview policy |
| Native v4 SSE connection and invalidation signal | Pass |
| OOB document title after boosted navigation | **Blocker:** content and URL change, title remains stale |
| Request classification | **Blocker:** targeted boosted request sends `HX-Request-Type: full` |
| Focus during SSE invalidation | **Blocker:** active focus is lost; repeated runs can remove the probe before the reload fetch settles |

The runtime now listens through lifecycle events rather than removed timing
response headers. Repository and route audits found no Furatena use of
`HX-Trigger-After-Swap` or `HX-Trigger-After-Settle`. Chirp also rejects those
headers before send whenever its managed htmx 4 tier is active.

The Kida shell added a dedicated OOB title target in #627. The current beta5
browser control now requires the destination title after a boosted navigation.

The author preview now handles Markdown edits through the catalog stream.
The beta5 browser test requires a single reload request and verifies that the
focused text field retains its contents and selection after the update.

## Baseline and promotion decision

The checked-in stable browser asset reports htmx `2.0.4`, while Chirp's managed
baseline policy and the task premise refer to `2.0.10`. That pre-existing drift
must be reconciled separately so future comparisons start from one declared
baseline; this evaluation does not silently change it.

Promotion requires all of the following:

1. OOB head metadata applies after a main-first v4 swap.
2. Targeted boosted requests are classified consistently by htmx and Chirp.
3. SSE invalidation preserves focus, selection, and deterministic reload ownership.
4. The stable 2.x asset and declared managed baseline agree.
5. The dedicated preview lane passes without compatibility-only event names.

This report records the beta5 evaluation. The shipped default is now htmx
4.0.2. Roll back to htmx 2.0.10 with `FURA_HTMX_PREVIEW=2.0.10`.
