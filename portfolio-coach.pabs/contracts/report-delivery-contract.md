# Report delivery contract

Cross-playbook rules for PortfolioCoach run output. Playbook-specific output contracts reference this file and add section minimums.

## Delivered artifact

Each run produces **exactly one user-facing markdown file** in the report folder:

```text
{userDatastore}/reports/<ReportBasename>/<ReportBasename>.md
```

| Token | Rule |
| --- | --- |
| `ReportBasename` | Same string as the report folder name: `<GenerationTimestamp>-<PlaybookReportId>-<PrimaryParameters>` |
| `GenerationTimestamp` | `YYYYMMDD-HHMMSS` (wall-clock at folder creation) |
| `PlaybookReportId` | PascalCase id from the playbook manifest (e.g. `MarketRegimeReview`) |
| `PrimaryParameters` | Playbook-specific suffix matching the folder pattern in each output contract (typically `<AnalysisStart>-<AnalysisEnd>`) |

Example:

```text
{userDatastore}/reports/20260703-103613-MarketRegimeReview-20260401-20260630/
  20260703-103613-MarketRegimeReview-20260401-20260630.md
```

### Timestamp rules

- Use actual generation time — no placeholders.
- Never overwrite an existing folder; create a new timestamp if the path exists.

## Assembly versus delivery

| Phase | Location | Lifecycle |
| --- | --- | --- |
| **Assembly** | `{agentWorkspace}` | CSVs, JSON fragments, scaffold markdown (e.g. `ReportSectionFragments.json`, `MarketResearch.md`, `Interview.md`, `ExitInterview.md`, scorecards). Temporary — not user delivery. |
| **Delivery** | `{userDatastore}/reports/<ReportBasename>/` | Single `<ReportBasename>.md` only. |

Execution agents:

1. Run skills; read assembly artifacts from `{agentWorkspace}`.
2. **Merge all narrative and quantitative content** from assembly artifacts into the delivered report file. Preserve the **union of content** the prior multi-file shape produced — do not drop sections because they moved out of separate files.
3. Embed tabular skill output as markdown tables or structured lists in the delivered report (do not rely on sibling CSV files for user-readable quantification).
4. Write only `<ReportBasename>.md` under the report folder.
5. Remove `{agentWorkspace}` for the run after verification (unless debugging or user requested retention).

Prior standalone markdown files (`MarketResearch.md`, `Interview.md`, `ExitInterview.md`, `*Scorecard.md`) and report-folder CSVs are **retired as delivery targets**. Their content belongs **inside** the delivered report file.

## Manifest pathTemplate

Playbook manifests set `outputs.primary.pathTemplate` to the delivered file path, for example:

```yaml
pathTemplate: >-
  {userDatastore}/reports/{timestamp}-MarketRegimeReview-{{analysisPeriodStart}}-{{analysisPeriodEnd}}/
  {timestamp}-MarketRegimeReview-{{analysisPeriodStart}}-{{analysisPeriodEnd}}.md
```

## Post-run verification

Self-verify per [PABS post-run checklist](https://github.com/4jeffclark/portableagentcommons/blob/main/pabs/standard/post-run-checklist.md):

- Report folder exists and contains **only** the delivered `.md` file (unless the user explicitly requested assembly retention for debugging).
- Delivered filename matches the report folder basename.
- All sections required by the playbook output contract are present in the delivered file, including content formerly split across separate markdown or CSV deliverables.

### Post-write persistence verification

After writing canonical tables or a delivered report, emit `TransferPlan.json` and **fresh-download** the remote `{userDatastore}` snapshot. Run:

```text
python -m pc_lib.cli verify-persistence --plan TransferPlan.json --remote-snapshot <dir> [--output PersistenceVerification.csv]
```

Never attest persistence from a local working copy, a workspace snapshot, or a self-attested `datastore-merge-complete` gate. `datastore-ingest` always leaves `persistenceVerified=false` until this check passes.

For every planned file (raw staged exports, all 10 canonical tables or their shard parts + `.parts.json` manifest, and delivered reports):

1. Compare the freshly downloaded remote bytes to the plan: **exact SHA-256 equality AND exact byte-size equality**.
2. Reject missing files, 0-byte destinations, placeholder stubs (`placeholder` or unresolved `$(cat ...)`), and hash mismatches.
3. Record `PersistenceVerification.csv` (`RelativePath,ExpectedBytes,RemoteBytes,ExpectedSha256,RemoteSha256,Match`).

### Three-tier persistence

Honor `TransferPlan.json` in this order. Do not mark `persistenceVerified=true` until `verify-persistence` passes against a freshly downloaded remote snapshot.

1. **Raw exports already in remote `inputs/`.** Always use server-side `copy_file` (`action: copy_from_input`, `sourceRelativePath: inputs/<name>`). Never re-upload those bytes as inline text.

2. **Small generated files** — every small canonical table and delivered `.md` report (typically under `inlineThresholdBytes`, default 5 KB) — **or all files** on platforms with a native local-file-path upload tool: upload directly to remote `{userDatastore}` at `destRelativePath`.

3. **Large generated files on inline-only connectors** (no local-file-path upload parameter; cannot reliably transmit large files inline — e.g. Grok Web writing `positions_lot_level.csv` to Google Drive):
   - **Pause before completing persistence** and ask the user to upload the file manually.
   - **Communication directive (MUST follow):**
     - One short, natural sentence explaining the limitation. Example: *My Google Drive connection can only write small files directly, so I need you to upload the full positions table.* No robotic jargon, no long apology.
     - Give **both** links so the user never has to hunt or navigate:
       1. A **direct download link or chat file attachment** for the generated file (e.g. `positions_lot_level.csv`).
       2. The **exact Google Drive URL of the target landing subfolder** from `destFolderRelativePath` (e.g. `https://drive.google.com/drive/folders/<data_canonical_folder_id>` for `data/canonical/`). Do **not** send only the datastore root URL.
     - Ask them to drop the file there and reply once it is uploaded.
   - **Resume and verify:** after the user confirms, fresh-read the file from remote `{userDatastore}`, run `verify-persistence --plan TransferPlan.json --remote-snapshot <dir>`, and **only then** set `persistenceVerified=true` and continue to downstream playbooks (`datastore-inventory`, `portfolio-composition-review`, and others).

Canonical CSVs are a **single human-readable file** by default (`--max-file-bytes 0`). Opt in to LF-only shards (data parts first, `.parts.json` last) only when `--max-file-bytes N` with `N > 0` is passed explicitly.

Each planned file includes `destFolderRelativePath` (the landing subfolder, e.g. `data/canonical`) and `destFileName`. Generated files larger than `inlineThresholdBytes` also set `needsUserAssistedUpload: true`.

Separate flags:

| Flag | Meaning |
| --- | --- |
| `localValidationPass` | Schema, row counts, and fail-closed business rules on the intended write |
| `persistenceVerified` | `verify-persistence` matched every planned file against a freshly downloaded remote snapshot |

A 0-byte or mismatched remote file must fail `verify-persistence` (non-zero exit, `persistenceVerified=false`). Downstream playbooks must not treat a local self-hash as remote proof.

Downstream playbooks (`datastore-inventory`, `portfolio-composition-review`, and others) **must** read and validate the persisted remote `{userDatastore}` copy. They must not trust an unverified local copy or a self-attested `datastore-merge-complete` gate.

Even when the user asks to post results in chat, the delivered `.md` report **MUST** still be written to `{userDatastore}/reports/` whenever a writable `{userDatastore}` is bound, unless the user explicitly waives persistence.
