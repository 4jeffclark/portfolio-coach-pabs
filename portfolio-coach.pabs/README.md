# PortfolioCoach

PABS stack — **six member playbooks** with composable overlays. Catalog: [repository README](../README.md).

## Execution model

Scaffold skills write CSVs and `ReportSectionFragments.json` under `{agentWorkspace}`. Agents merge all content into a single delivered report file:

```text
{userDatastore}/reports/{timestamp}-{PlaybookReportId}-{params}/{timestamp}-{PlaybookReportId}-{params}.md
```

See [`contracts/report-delivery-contract.md`](contracts/report-delivery-contract.md).

## Try it

- *Inventory my datastore.*
- *Portfolio composition review for May 2026.*
- *Symbol trade review for MSFT.*

## Read-only behavior tree

This pack is a read-only PABS behavior tree. Execution MUST NOT write durable outputs, reports, or user data into `portfolio-coach.pabs/`. Persistent data and reports belong under the bound `{userDatastore}`, which is outside this pack.

This pack does not include user data. Bind `{userDatastore}` to a new, user-provided writable directory outside this pack, place the user's E*TRADE exports in `{userDatastore}/inputs/`, and run `datastore-ingest` to create a fresh baseline. See [`contracts/user-datastore-layout.md`](contracts/user-datastore-layout.md).
