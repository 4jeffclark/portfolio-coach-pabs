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

1. Run `scripts/run.py` with `--datastore` and `--workspace`
2. Read `MergeLog.csv`, `Metrics.csv`, and `ReportSectionFragments.json`
3. Merge all scaffold output into the delivered report file per `contracts/report-delivery-contract.md` and `contracts/datastore-ingest-report-artifact-contract.md`
4. After writing canonical tables or the delivered report, **fresh-read** each expected file from remote `{userDatastore}` (never a local working copy). Require exact SHA-256 **and** byte-size equality versus local source. Record `PersistenceVerification.csv`. A 0-byte or mismatched remote file fails the run. Chat-only delivery does not waive `{userDatastore}/reports/` persistence unless explicitly waived.
5. Separate `localValidationPass` from `persistenceVerified`. Overall `validationPass` requires **both** true. Fail closed on 0-row raw parses, missing required canonical files (for example `positions_lot_level.csv` when portfolio raw exports exist), empty `cash.csv` / missing `PortfolioCashOnDeposit` when the export contained `CASH`, `$0` market value on non-empty positions, and `TOTAL` not reconciling to positions MV + `PortfolioCashOnDeposit`.
6. Empty `account_history.csv` and `balances.csv` are written with standard column headers and LF line endings. `ingestion_manifest.csv` `OriginalFileName` is the original upload name, not the staged timestamped name. Report `packVersion` and `packCommitSha`.

## Scripts

```powershell
python scripts/run.py --datastore $env:USER_DATASTORE --workspace $env:AGENT_WORKSPACE
```

## References

- `contracts/datastore-contract.md` — merge and rebuild rules

## Outputs

Assembly-only under `{agentWorkspace}` (embed in delivered report):

- `MergeLog.csv` — staging outcomes for `inputs/` attachments
- `Metrics.csv` — rebuild and validation summary, including `portfolioSymbolCountBefore`, `portfolioSymbolCountAfter`, `portfolioSymbolCountDelta`, `positionRowsBefore`, `positionRowsAfter` when rebuild runs (before/after use the same `mapping_universe` inputs)
- `ReportSectionFragments.json` — scaffold text for ingest report sections

## Used by

- `layer3-playbooks/datastore-ingest`
