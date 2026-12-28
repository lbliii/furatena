# Can a team catch a bad release without moving its site?

**Decision pending.** This is the operator protocol for the [external pilot](https://github.com/lbliii/furatena/issues/123). The repository supplies a synthetic rehearsal. Only independent teams can supply the field evidence.

## Reserve the questions before tuning

1. Recruit three outside teams maintaining two supported releases. Obtain consent for the specific questions, hosts, clients, retention window and publication of anonymized aggregates. Appoint a release owner, an independent reader and a reviewer for each team. Keep identities, tickets, recordings and raw reports in each team's controlled storage. Never put private text in a public search URL or issue.
2. Have the owner choose ten recent support tasks per team without looking at rankings. Exclude development fixtures. Include alternate wording, conflicting commands across releases, obsolete instructions, an unsupported feature, missing evidence and synthetic restricted content under a controlled audience. Keep the restricted fixture local. Use an authorized independent check for restricted behavior. Public reader tools are anonymous.
3. Freeze the source revision, product version, access scope, question, primary and acceptable sections or refusal, required action and observable result per task. Record the expected outcome privately before revealing the competing systems. Include alternative routes that work. Have the reviewer adjudicate disagreements. Use fresh held-out questions after tuning.
4. Fix a common time budget, device, client and model version. Alternate which site goes first. Use independent readers or reset state between tasks. Agree in advance on a positive minimum gain in completed tasks or staff minutes saved per release. Include maintenance, review, corrections and help from Furatena staff. Store the dated protocol and inputs on an immutable private revision. Record deviations and repeat invalid comparisons.

## Rehearse and collect

Use the development checkout with the locked dependencies. The template demonstrates the file shapes with invented observations. The rehearsal exercises arithmetic and cannot authorize a switch.

```sh
uv run python scripts/compare_site_trials.py --rehearse
uv run python scripts/compare_site_trials.py --template /tmp/example-trial
```

Create a **separate private directory** outside the repository. Set `TRIAL` to that directory. Create its own `plan.json` and [questions.json](../content/furatena/docs/operations/check-and-lint.md#test-a-guide-you-already-have). Use opaque IDs. Use `synthetic: false` only after the independent protocol is in place and all synthetic observations have been discarded. The plan holds the frozen goals and per-case metadata. Fill in actual maintenance minutes after observation without altering goals.

For each approved public comparison, replay the same file on each preview. Adapt selectors for the current site. Supply the public reader origin only where supported. A nonzero evaluation can be a genuine regression. Keep the JSON and distinguish an actual miss from a failed tool before scoring.

```sh
uv run fura evals --questions "$TRIAL/questions.json" --preview "$CURRENT" --json > "$TRIAL/current.json"
uv run fura evals --questions "$TRIAL/questions.json" --preview "$CANDIDATE" --reader "$READER" --json > "$TRIAL/candidate.json"
uv run python scripts/compare_site_trials.py --collect "$TRIAL"
```

If different teams use separate sites, run each team's subset privately on **its own** two hosts. Never send another team's questions to either host. Pair each subset separately. The authorized coordinator combines the adjudicated records by opaque ID for the full score within the agreed data boundary. If consent excludes sharing raw data, keep the trial pending until an approved comparison is possible.

Collection creates `observations.json` once. It leaves unobserved values empty. It cannot score a model from search alone. For another vendor's client, enter the equivalent observations from its native trace. Keep the raw trace private. The public reader reports one citation. Use an independently recorded ranked result list to credit second or third place.

## Adjudicate each pair

| Record | How to decide |
| --- | --- |
| `first`, `browser_useful` | Save the first destination or explicit empty state. Open it. A different section counts as useful if the reader can complete the task there. |
| `edition`, `revision`, `audience` | Record the observed edition, common underlying content revision and audience. Keep the immutable citation revision separately. Check the version against the installed product. |
| `evidence`, `rank`, `citation`, `citation_valid` | Record a cited target and one-based rank, a deliberate refusal or a genuine miss. Verify the link and supporting passage. Leave failed tools unavailable. A missing result from a timeout earns no credit. |
| `answer_ref`, `client`, `model`, `agent_correct` | Retain a private reference to the actual answer and versions. Judge instructions or refusal independently, even when retrieval succeeded. |
| `seconds`, `task_completed` | Time from the prompt to a verified outcome or the common cutoff. Have the reader perform the action on the intended release. For unsupported tasks require a justified refusal. |
| `disclosure`, `silent_switch`, `broken_permalink` | Test with harmless controlled markers. Record each observed violation. Stop immediately on exposure and follow the team's incident process. Never publish the content. |

For the onboarding exercise, time a new maintainer from opening an existing repository to the first actionable regression. Record the repair, help required and whether it took at most 15 minutes separately from installation and imported-site activation.

## Decide

```sh
uv run python scripts/compare_site_trials.py --trial "$TRIAL"
```

The denominator stays at 30. Incomplete pairs prevent advancement. Require at least 27 appropriate top-three evidence selections or justified refusals, no candidate disclosures, silent edition switches or broken permanent links, and the agreed improvement for each team advancing. Inspect actual agent errors, task regressions and maintenance time even when thresholds are met. Keep existing release gates. If the incumbent does as well for less work, retain the standalone check.

Record the date, protocol revision, approved aggregate outcomes, limitations and decision in the [pilot](https://github.com/lbliii/furatena/issues/123). Continue with the [independent publishing exercise](STUDIO_ONBOARDING.md) only for qualifying teams. Report unavailable evidence explicitly.
