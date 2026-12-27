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
4. **Read the persisted remote `{userDatastore}` copy** (canonical CSVs under `data/canonical/` or legacy `canonical/`). Do not clear the gate from a workspace working copy.
5. Fresh-read destination files: headers, exact row count, **exact SHA-256**, and **exact byte-size** versus the ingest local source when available. 0-byte or placeholder files fail closed.
6. Clear the `datastore-merge-complete` gate only when `localValidationPass` **and** `persistenceVerified` are both true — never by self-attestation.

When the user supplies new exports, run `datastore-ingest` before analytic playbooks.

## Post-write persistence verification

After writing canonical tables (ingest) or a delivered report, **fresh-read** every expected file from the actual remote `{userDatastore}` destination (never a local working copy): CSV headers, exact row count, exact SHA-256 equality, and exact byte-size equality. Existence and non-zero size are not enough (an 11-byte `placeholder` file or a 0-byte Drive write must fail). Record the comparison table. Overall pass requires `localValidationPass` **and** `persistenceVerified`. Chat-only delivery does **not** waive writing `{userDatastore}/reports/<ReportBasename>/<ReportBasename>.md` when a writable `{userDatastore}` is bound unless the user explicitly waives persistence.

## Outputs

- Datastore range summary for structured input discovery
- Cleared `datastore-merge-complete` gate only after remote `{userDatastore}` read-back verification
