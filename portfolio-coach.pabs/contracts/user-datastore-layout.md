# PortfolioCoach user datastore layout

Bind `userDatastore` to a host directory. Use this structure beneath it:

```text
{userDatastore}/
  data/
    raw/etrade/
    canonical/
    knowledge/          # standard knowledge root (optional)
  knowledge/            # legacy knowledge root (optional)
  reports/
  inputs/
```

## Layout resolution

`pc-lib` resolves paths with this precedence:

### Data paths

1. **Standard** — `data/canonical/` and `data/raw/etrade/` when either exists
2. **Legacy** — `canonical/` and `raw/etrade/` at datastore root when standard paths are absent
3. **Default** — standard paths for new datastores

When both data layouts exist, standard wins.

### Knowledge paths

1. **Standard** — `data/knowledge/` when present
2. **Legacy** — `knowledge/` at datastore root when standard knowledge path is absent
3. **Default** — `data/knowledge/` for new datastores

When both knowledge layouts exist, standard wins. Prefer migrating legacy layouts to the standard `data/` prefix.

## Raw data

`{userDatastore}/data/raw/etrade/` — immutable E*TRADE exports (or legacy `raw/etrade/`).

Supported export types: `balances`, `account_history`, `orders`, `portfolio_lot_level`.

## Canonical data

`{userDatastore}/data/canonical/` — normalized CSV tables per [`datastore-contract.md`](datastore-contract.md).

Each of the 10 contract tables may be stored as a single `<stem>.csv` **or** as generation-tagged shards (`<stem>.g<generation>.part-NNN.csv`) plus `<stem>.parts.json`. Helpers in `pc-lib` read either shape transparently. Do not mix an old generation's parts with a new rebuild.

## Persistence and Drive uploads

- Raw staging from `{userDatastore}/inputs/` should use server-side `copy_file` when the connector supports it (`TransferPlan.json` `action: copy_from_input`).
- Canonical tables are single CSVs by default (`--max-file-bytes 0`). Opt in to plain-CSV parts (then `.parts.json` last) with `--max-file-bytes N` (`N > 0`).
- Large generated files on inline-only connectors use `needsUserAssistedUpload` plus `destFolderRelativePath` (e.g. `data/canonical`) so the user can drop the file in that landing folder. See [`report-delivery-contract.md`](report-delivery-contract.md).
- `persistenceVerified` is true only after `verify-persistence` against a freshly downloaded remote snapshot. Never set it by hashing the local working copy against itself.

## Knowledge

`{userDatastore}/data/knowledge/` — durable portfolio memory per [`persistent-knowledge-model.md`](persistent-knowledge-model.md). Legacy `{userDatastore}/knowledge/` at datastore root is still resolved when the standard path is absent.

Domains: `holdings/`, `themes/`, `theses/`, `policies/`, `market/`, `reports/`, `analytics/`.

| Playbook | Reads knowledge? |
| --- | --- |
| `datastore-inventory` | Optional future extension (knowledge health inventory) |
| `portfolio-composition-review` | Yes — baseline maps and registries |
| `market-regime-review` | Optional — proxy registry |
| `symbol-trade-review` | Optional — holdings map for symbol context |
| `trading-activity-review` | Optional — holdings map for activity tagging |

## Reports

`{userDatastore}/reports/` — immutable run output folders per playbook report contracts.

## Inputs

`{userDatastore}/inputs/` — optional session attachments pending merge.

## Fresh baseline

This pack does not include a datastore. For a fresh baseline, create a new writable `{userDatastore}` outside this pack with the standard directories `data/raw/etrade/`, `data/canonical/`, `inputs/`, and `reports/`. Place the user's E*TRADE exports in `{userDatastore}/inputs/` and run `datastore-ingest` to create the initial canonical data. Do not copy an existing datastore into this pack.

## Post-run verification

Self-verify report folders per [PABS post-run checklist](https://github.com/4jeffclark/portableagentcommons/blob/main/pabs/standard/post-run-checklist.md).
