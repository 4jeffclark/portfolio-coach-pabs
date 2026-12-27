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

When the user supplies new exports, run `datastore-ingest` (with `--max-file-bytes 40000` for inline-text Drive connectors) before analytic playbooks. Prefer server-side `copy_file` for raw files already in remote `inputs/`.

## Post-write persistence verification

After writing canonical tables (ingest) or a delivered report, download a fresh remote snapshot and run `python -m pc_lib.cli verify-persistence`. `datastore-ingest` emits `TransferPlan.json` with `persistenceVerified=false` and must not flip that flag locally. Existence and non-zero size are not enough (an 11-byte `placeholder` file, a 0-byte Drive write, or an unresolved `$(cat ...)` stub must fail). Chat-only delivery does **not** waive writing `{userDatastore}/reports/<ReportBasename>/<ReportBasename>.md` when a writable `{userDatastore}` is bound unless the user explicitly waives persistence.

## Outputs

- Datastore range summary for structured input discovery
- Cleared `datastore-merge-complete` gate only after remote `{userDatastore}` read-back verification
