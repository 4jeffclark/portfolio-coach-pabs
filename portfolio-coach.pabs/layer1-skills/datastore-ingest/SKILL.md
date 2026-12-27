---
name: datastore-ingest
compatibility: Requires Python 3.11+ when running bundled scripts
outputCompleteness: scaffold
description: Stage session exports, rebuild canonical E*TRADE tables, and validate merged datastore.
metadata:
  packId: portfolio-coach
  layer: '1'
---

## Procedure

1. Run `scripts/run.py` with `--datastore` and `--workspace`. Default `--max-file-bytes 0` writes each canonical table as one human-readable CSV (including `positions_lot_level.csv`). Pass `--max-file-bytes N` (`N > 0`) only to opt in to sharding.
2. Read `MergeLog.csv`, `Metrics.csv`, `TransferPlan.json`, and `ReportSectionFragments.json`
3. Merge all scaffold output into the delivered report file per `contracts/report-delivery-contract.md` and `contracts/datastore-ingest-report-artifact-contract.md`
4. Persist per `TransferPlan.json` using the three-tier strategy:
   1. **Raw exports already in remote `inputs/`:** server-side `copy_file` (`action: copy_from_input`). Never re-upload inline text.
   2. **Small generated files** (canonical tables and delivered `.md` reports, typically under `inlineThresholdBytes` / 5 KB) — or **all files** on platforms with a native file-path upload tool: upload directly to remote `{userDatastore}` at `destRelativePath`.
   3. **Large generated files on inline-only connectors** (no local-file-path upload; cannot reliably send large files inline, e.g. `positions_lot_level.csv` on Grok Web): **pause** before completing persistence.
      - One short natural sentence for the limitation, e.g. *My Google Drive connection can only write small files directly, so I need you to upload the full positions table.*
      - Give **both**: a download link or chat attachment for the generated file, **and** the exact Drive URL of `destFolderRelativePath` (e.g. `https://drive.google.com/drive/folders/<data_canonical_folder_id>` for `data/canonical/` — not the datastore root).
      - Ask the user to drop the file there and reply once it is uploaded.
5. After every planned file is in remote `{userDatastore}` (including any user-assisted upload), download a fresh snapshot and run `python -m pc_lib.cli verify-persistence --plan TransferPlan.json --remote-snapshot <dir>`. `datastore-ingest` always emits `persistenceVerified=False` until that check passes. Never hash the local working copy against itself. Only then mark `persistenceVerified=True` and continue to downstream playbooks.
6. Separate `localValidationPass` from `persistenceVerified`. Fail closed on 0-row raw parses, missing/corrupt required canonical files (single CSV or shards), empty `cash.csv` / missing `PortfolioCashOnDeposit` when the export contained `CASH`, `$0` market value on non-empty positions, and `TOTAL` not reconciling to positions MV + `PortfolioCashOnDeposit`.
7. Empty `account_history.csv` and `balances.csv` are written with standard column headers and LF line endings. `ingestion_manifest.csv` `OriginalFileName` is the original upload name, not the staged timestamped name. Report `packVersion` and `packCommitSha`.

## Scripts

```powershell
python scripts/run.py --datastore $env:USER_DATASTORE --workspace $env:AGENT_WORKSPACE
python -m pc_lib.cli verify-persistence --plan TransferPlan.json --remote-snapshot $env:REMOTE_SNAPSHOT
```

Opt-in sharding (only when needed):

```powershell
python scripts/run.py --datastore $env:USER_DATASTORE --workspace $env:AGENT_WORKSPACE --max-file-bytes 40000
```

## References

- `contracts/datastore-contract.md` — merge and rebuild rules
- `contracts/report-delivery-contract.md` — three-tier persistence and user-assisted large-file handoff

## Outputs

Assembly-only under `{agentWorkspace}` (embed in delivered report):

- `MergeLog.csv` — staging outcomes for `inputs/` attachments
- `Metrics.csv` — rebuild and validation summary, including `portfolioSymbolCountBefore`, `portfolioSymbolCountAfter`, `portfolioSymbolCountDelta`, `positionRowsBefore`, `positionRowsAfter` when rebuild runs (before/after use the same `mapping_universe` inputs). `persistenceVerified` is `False` until remote `verify-persistence`.
- `TransferPlan.json` — every physical remote path (raw `copy_from_input`, all 10 canonical tables/parts with manifest last, reports). Each file includes `destFolderRelativePath` (landing subfolder, e.g. `data/canonical`) and `needsUserAssistedUpload` when the generated file exceeds `inlineThresholdBytes`.
- `ReportSectionFragments.json` — scaffold text for ingest report sections

## Used by

- `layer3-playbooks/datastore-ingest`
