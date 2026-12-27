# Workflow — datastore-merge-and-validate

## Workflow Id

`datastore-merge-and-validate`

## Layer

0 — infrastructure

## Workflow kind

**Validate-only prelude** for analytic playbooks. Confirms the bound datastore is readable and notes available date range. Does not stage attachments or rebuild canonical tables — use the `datastore-ingest` playbook for that.

## Purpose

Validate the bound datastore layout and report available date range for input discovery.

## Procedure

1. Resolve layout per [`contracts/user-datastore-layout.md`](../contracts/user-datastore-layout.md)
2. Validate existing canonical tables are present and readable; note layout warnings from `pc-lib`
3. Summarize available date range from `ingestion_manifest.csv` or canonical date columns
4. **Read the persisted remote `{userDatastore}` copy** (canonical CSVs or `<stem>.parts.json` + parts under `data/canonical/` or legacy `canonical/`). Do not clear the gate from a workspace working copy.
5. Run `verify-persistence --plan TransferPlan.json --remote-snapshot <fresh-download>` so every planned raw file, canonical table/shard, and report matches exact SHA-256 **and** byte size. 0-byte, placeholder, `$(cat ...)`, or hash-mismatched files fail closed. Never compare a local file to itself and call that `persistenceVerified`.
6. Clear the `datastore-merge-complete` gate only when `localValidationPass` **and** `persistenceVerified` are both true — never by self-attestation.

When the user supplies new exports, run `datastore-ingest` before analytic playbooks. Default `--max-file-bytes 0` writes single-file canonical CSVs. Pass `--max-file-bytes N` (`N > 0`) only to opt in to sharding.

Persist with the three-tier strategy in [`report-delivery-contract.md`](../contracts/report-delivery-contract.md):

1. Raw files already in remote `inputs/` — server-side `copy_file` (`action: copy_from_input`); never inline re-upload.
2. Small generated files (typically under 5 KB), or any file on a native file-path upload connector — upload directly.
3. Large generated files on inline-only connectors (e.g. `positions_lot_level.csv` via Grok Web) — **pause**, explain the limit in one short sentence, give a download/attachment **and** the exact Drive URL of `destFolderRelativePath` (e.g. `data/canonical/`, not the datastore root), wait for the user to drop the file there, then fresh-read and `verify-persistence` before `persistenceVerified=true`.

## Post-write persistence verification

After writing canonical tables (ingest) or a delivered report, download a fresh remote snapshot and run `python -m pc_lib.cli verify-persistence`. `datastore-ingest` emits `TransferPlan.json` with `persistenceVerified=false` and must not flip that flag locally. Existence and non-zero size are not enough (an 11-byte `placeholder` file, a 0-byte Drive write, or an unresolved `$(cat ...)` stub must fail). Chat-only delivery does **not** waive writing `{userDatastore}/reports/<ReportBasename>/<ReportBasename>.md` when a writable `{userDatastore}` is bound unless the user explicitly waives persistence.

## Outputs

- Datastore range summary for structured input discovery
- Cleared `datastore-merge-complete` gate only after remote `{userDatastore}` read-back verification
