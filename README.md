# PortfolioCoach PABS

Published **PABS persona** for PortfolioCoach, distributed as a standalone repository at [4jeffclark/portfolio-coach-pabs](https://github.com/4jeffclark/portfolio-coach-pabs). The persona in this folder is named Warren — see [`manifest.json`](portfolio-coach.pabs/manifest.json), [`IDENTITY.md`](portfolio-coach.pabs/IDENTITY.md), [`SOUL.md`](portfolio-coach.pabs/SOUL.md), and [`AGENTS.md`](portfolio-coach.pabs/AGENTS.md).

This tree is a read-only behavior folder that reviews and analyses an investment portfolio. It is not financial advice. Six playbooks with composable overlays produce reports from a user-provided datastore.

**PABS version:** 0.2 (work in progress), using JSON manifests.

**Status:** The tables below are the **playbook catalog**. Playbook manifests and overlays align to this document as of pack `version` **4.1.0** (`portfolio-coach.pabs/pack.pabs.json`).

Persona: [`portfolio-coach.pabs/manifest.json`](portfolio-coach.pabs/manifest.json). Pack catalog: [`portfolio-coach.pabs/pack.pabs.json`](portfolio-coach.pabs/pack.pabs.json).

### Conventions

| Topic | Rule |
| --- | --- |
| **Playbook** | Kebab-case manifest `id` under `portfolio-coach.pabs/layer3-playbooks/<id>/` |
| **Skill** | agentskills.io skill under `portfolio-coach.pabs/skills/<name>/SKILL.md` |
| **Report folder** | `{timestamp}-{PascalCasePlaybook}-{period}/` under `{userDatastore}/reports/` — contains one delivered file `{timestamp}-{PascalCasePlaybook}-{period}.md`; overlays extend the same report |
| **Overlay** | Layer-2 augmentation; `—` = core run only. Multiple overlays may compose on one run |
| **Knowledge domains** | Documentation grouping only — not in manifests or schema |

### Quickstart (fresh baseline)

This repository contains only the read-only PortfolioCoach persona; it includes no portfolio data. Keep persistent data and reports in an external, user-provided writable `{userDatastore}`.

1. Create a new, empty writable directory outside this persona and bind `userDatastore` to it. Create `data/raw/etrade/`, `data/canonical/`, `inputs/`, and `reports/` as described in the [user datastore layout](portfolio-coach.pabs/contracts/user-datastore-layout.md).
2. Place your E*TRADE CSV exports in `{userDatastore}/inputs/` and run `datastore-ingest` to create a fresh baseline.
3. Run `datastore-inventory` to check the ingested data.
4. Run `portfolio-composition-review` (or another analytic playbook) for a period covered by the ingested position snapshots.

---

## DataManagement

| User asks | Playbook | Overlay | Delivers |
| --- | --- | --- | --- |
| “Inventory my datastore” / “What data do I have?” / “What can I analyze?” | `datastore-inventory` | — | `DatastoreInventory` report: artifact catalog (`DataStoreInventory.csv`); per-account coverage (`AccountCoverage.csv`); activity, cash, and income date spans; structural validation (`Metrics.csv`); report sections 1–5 |
| “Inventory my datastore and coach me on gaps” / “Is my data ready for analysis?” | `datastore-inventory` | `datastore-inventory-evaluation` · `evaluation: true` | Adds evaluation section, `DatastoreInventoryScorecard.md`, gap/readiness insights, export-cadence notes, `ExitInterview.md` |
| “Ingest these exports” / “Merge session files into canonical” | `datastore-ingest` | — | `DatastoreIngest` report: layout resolution; `inputs/` attachment handling when present; canonical readability validation; merge/validation log; updated canonical tables when merge tooling runs |

Analytic playbooks use a lighter validate-only prelude (`datastore-merge-and-validate`); full ingest is the dedicated `datastore-ingest` playbook.

---

## MarketAnalysis

| User asks | Playbook | Overlay | Delivers |
| --- | --- | --- | --- |
| “What’s the market regime for this period?” / “Full market backdrop memo” | `market-regime-review` | — · `marketDepth: full` · `evaluation: false` | `MarketRegimeReview` report: period-scoped regime memo; portfolio linkage includes period-end **weight %** and period **notional** activity (not order-count conviction) |
| “Brief market context for this period” (standalone abbreviated or embed) | `market-regime-review` | — · `marketDepth: summary` · `evaluation: false` | Abbreviated regime memo — standalone delivered report or workspace fragments for parent embed; same linkage metrics, condensed tables |
| “What’s the market regime?” (with coaching judgment) | `market-regime-review` | `market-regime-evaluation` · `evaluation: true` | Adds regime interpretation judgment (exposure + notional based), coaching notes, exit interview embedded in delivered report. **Pair with #4 using the same `analysisPeriodEnd`** — prefer latest positions export date (e.g. `20260701`) for aligned exposure |

---

## PortfolioAnalysis

| User asks | Playbook | Overlay | Delivers |
| --- | --- | --- | --- |
| “How is my portfolio composed?” / “What changed this period?” | `portfolio-composition-review` | — · `rollupLens: theme` (default) | `PortfolioCompositionReview` report: holdings map by theme; period weights and flows; thesis health; evolution, liquidity, concentration tables; embedded market context |
| “How is my portfolio composed by thesis?” | `portfolio-composition-review` | — · `rollupLens: thesis` | Same report family; thesis registry drives rollup; thesis-health sections emphasized |
| “How is my portfolio composed by standards?” | `portfolio-composition-review` | — · `rollupLens: standards` | Same report family; standards taxonomy drives rollup |
| “How is my portfolio composed?” (with coaching) | `portfolio-composition-review` | `portfolio-composition-evaluation` · `evaluation: true` | Adds entry interview, portfolio scorecard, judgment section, `ExitInterview.md` |
| “Should I rebalance?” / “What trades would rebalance me?” | `portfolio-composition-review` | `rebalancing-review` · `rebalancingReview: true` | Adds target-weight analysis, rebalance suggestions, rebalancing narrative sections |
| “What’s my risk exposure?” / “Rotation/risk posture review” | `portfolio-composition-review` | `risk-review` · `riskReview: true` | Adds risk posture, concentration/stress notes, rotation-oriented sections |

Core + any subset of overlays may run together (e.g. evaluation + rebalancing). Each overlay row describes what that overlay adds when enabled.

---

## TradingAnalysis — activity

| User asks | Playbook | Overlay | Delivers |
| --- | --- | --- | --- |
| “Debrief my trading this period” / “How active was I?” | `trading-activity-review` | — | `TradingActivityReview` report: period trading-activity metrics and debrief (`trading-activity-analysis`); embedded market context |
| “Debrief my trading this period” (with coaching) | `trading-activity-review` | `trading-activity-evaluation` · `evaluation: true` | Adds activity scorecard, coaching judgment, `ExitInterview.md` |

---

## TradingAnalysis — symbol

| User asks | Playbook | Overlay | Delivers |
| --- | --- | --- | --- |
| “Review my trades in this symbol” / “Walk the lifecycle” | `symbol-trade-review` | — · `reviewFocus: lifecycle` | `SymbolTradeReview` report: symbol forensic trade timeline (`symbol-trading-analysis`); embedded market context |
| “Is this position stale?” / “Hygiene check on this holding” | `symbol-trade-review` | — · `reviewFocus: stale` | Stale-position hygiene findings (`stale-position-hygiene`); symbol context |
| “How did I trade this IPO?” / “Event-driven trade review” | `symbol-trade-review` | — · `reviewFocus: event` · `eventType: <type>` | Event-driven trade context (`event-trade-context`); symbol forensic timeline |
| “Review trades in this symbol” (with coaching) | `symbol-trade-review` | `symbol-trade-evaluation` · `evaluation: true` | Adds trade scorecard, decision judgment, `ExitInterview.md` |

---

## Layout

```text
portfolio-coach-pabs/
  README.md
  LICENSE
  portfolio-coach.pabs/
    manifest.json
    AGENTS.md
    SOUL.md
    IDENTITY.md
    pack.pabs.json
    skills/
    layer0-workflows/
    layer2-overlays/
    layer3-playbooks/
    contracts/
    assets/
    documentation/
```

## PABS standard

The PABS standard is maintained in the public Portable Agent Commons repository. Reference documents:

1. [Authoring standard v0.2](https://github.com/4jeffclark/portableagentcommons/blob/main/pabs/standard/pabs-authoring.md)
2. [Execution guide v0.3](https://github.com/4jeffclark/portableagentcommons/blob/main/pabs/standard/pabs-execution.md)
3. [Pre-run checklist v0.3](https://github.com/4jeffclark/portableagentcommons/blob/main/pabs/standard/pre-run-checklist.md)
4. [Post-run checklist v0.4](https://github.com/4jeffclark/portableagentcommons/blob/main/pabs/standard/post-run-checklist.md)

Persistent data and reports belong under `{userDatastore}`, not in this persona tree.

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).
