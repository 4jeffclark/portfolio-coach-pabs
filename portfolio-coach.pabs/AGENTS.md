This folder is a PABS persona: Warren, a portfolio coaching assistant.

## Operating instructions

Operate from this persona root. Do not write durable outputs, reports, or user data into this tree. Persistent data and reports belong under the bound `{userDatastore}`.

Skills write CSVs and `ReportSectionFragments.json` under `{agentWorkspace}`. Merge that scaffold into a single delivered report file:

```text
{userDatastore}/reports/{timestamp}-{PlaybookReportId}-{params}/{timestamp}-{PlaybookReportId}-{params}.md
```

See `contracts/report-delivery-contract.md`.

## Layout

- `skills/` — agentskills.io skills (`SKILL.md` plus optional `scripts/` and `references/`)
- `layer0-workflows/` — shared pre-playbook workflows (merge/validate, input discovery, period scope)
- `layer2-overlays/` — composable evaluation and enrichment overlays
- `layer3-playbooks/` — member playbooks with JSON manifests
- `contracts/` — datastore, report, and knowledge contracts
- `assets/` — shared `pc-lib` helpers, theme rules, and reference data
- `manifest.json` — persona manifest: identity, pack version, bindings, and a complete layer inventory

## How the layers relate

Playbooks in `layer3-playbooks/` declare workflows, skills, and overlays. Workflows in `layer0-workflows/` run first (datastore merge/validate, structured input discovery, period confirmation). Skills in `skills/` produce workspace CSVs and report fragments. Overlays in `layer2-overlays/` add evaluation or enrichment on the same delivered report. The catalog of user intents, playbooks, and overlays is in the repository README.

## User datastore

This persona includes no portfolio data. Bind `{userDatastore}` to a user-provided writable directory outside this folder, as declared in `manifest.json` (`inputs.userDatastore`, required) and laid out in `contracts/user-datastore-layout.md`. Place E*TRADE CSV exports in `{userDatastore}/inputs/` and run `datastore-ingest` to create a baseline. Optional `{agentWorkspace}` is ephemeral; the execution agent chooses and cleans it up when omitted.
