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

1. Run `scripts/run.py` with `--datastore`, `--workspace`, and `--max-file-bytes 40000` (pass `0` to disable sharding)
2. Read `MergeLog.csv`, `Metrics.csv`, `TransferPlan.json`, and `ReportSectionFragments.json`
3. Merge all scaffold output into the delivered report file per `contracts/report-delivery-contract.md` and `contracts/datastore-ingest-report-artifact-contract.md`
4. Upload per `TransferPlan.json`: raw files with `action: copy_from_input` use server-side `copy_file` from remote `inputs/` (do not re-upload 82 KB inline). Canonical shards upload data parts first and `.parts.json` last.
5. Download a fresh remote `{userDatastore}` snapshot and run `python -m pc_lib.cli verify-persistence --plan TransferPlan.json --remote-snapshot <dir>`. `datastore-ingest` always emits `persistenceVerified=False` until that check passes. Never hash the local working copy against itself.
6. Separate `localValidationPass` from `persistenceVerified`. Fail closed on 0-row raw parses, missing/corrupt required canonical files (single CSV or shards), empty `cash.csv` / missing `PortfolioCashOnDeposit` when the export contained `CASH`, `$0` market value on non-empty positions, and `TOTAL` not reconciling to positions MV + `PortfolioCashOnDeposit`.
7. Empty `account_history.csv` and `balances.csv` are written with standard column headers and LF line endings. `ingestion_manifest.csv` `OriginalFileName` is the original upload name, not the staged timestamped name. Report `packVersion` and `packCommitSha`.

## Scripts

```powershell
python scripts/run.py --datastore $env:USER_DATASTORE --workspace $env:AGENT_WORKSPACE --max-file-bytes 40000
python -m pc_lib.cli verify-persistence --plan TransferPlan.json --remote-snapshot $env:REMOTE_SNAPSHOT
```

## References

- `contracts/datastore-contract.md` — merge and rebuild rules

## Outputs

Assembly-only under `{agentWorkspace}` (embed in delivered report):

- `MergeLog.csv` — staging outcomes for `inputs/` attachments
- `Metrics.csv` — rebuild and validation summary, including `portfolioSymbolCountBefore`, `portfolioSymbolCountAfter`, `portfolioSymbolCountDelta`, `positionRowsBefore`, `positionRowsAfter` when rebuild runs (before/after use the same `mapping_universe` inputs). `persistenceVerified` is `False` until remote `verify-persistence`.
- `TransferPlan.json` — every physical remote path (raw `copy_from_input`, all 10 canonical tables/parts with manifest last, reports)
- `ReportSectionFragments.json` — scaffold text for ingest report sections

## Used by

- `layer3-playbooks/datastore-ingest`
