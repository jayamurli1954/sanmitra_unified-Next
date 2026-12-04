# ADR-018: OfficeMitra AI agents — software-agnostic runtime + Morning Brief

**Status:** Accepted
**Date:** 2026-12-04
**Product scope:** OfficeMitra AI — daily automation agents for SMEs, CAs and business leaders
**Depends on:** [ADR-014](ADR-014-officemitra-ca-analysis-pack.md) (MIS ingestion paths), [ADR-015](ADR-015-officemitra-review-workspaces.md) (CSV/Excel first; no live-ledger writes)

## Context

We want AI agents that people use every day for automation, not reports they open
occasionally. The agents must work **whatever accounting software the business
uses**: MitraBooks, Tally, Busy, Zoho Books, QuickBooks, Marg or plain Excel.
Building agents directly on MitraBooks services would lock them to MitraBooks.

## Decision

1. **Agents live in OfficeMitra** (`app/modules/office_ai/agents/`), the
   software-agnostic AI layer, not in the MitraBooks business module. The UI is a tab
   in the shared OfficeMitra workspace, so it appears in the standalone OfficeMitra
   app and inside MitraBooks.

2. **One canonical Business Snapshot** (`agents/snapshot.py`): cash and bank,
   optional income/expense FYTD, GST payable, GST registration type, and open
   receivable/payable bills (party, bill no, dates, outstanding). Agents read **only**
   this. They never call a ledger directly.

3. **Source adapters** fill the snapshot (`agents/sources/`):
   - `mitrabooks`: live and read-only, through existing service interfaces.
   - `upload`: an `.xlsx` export from any software. Common Indian export headers
     (Tally "Party's Name / Ref. No. / Pending Amount / Due on", Dr/Cr suffixes,
     title rows above the header) are recognised. A template is downloadable.
   - `auto`: MitraBooks when enabled, else the latest upload.
   New sources (Tally live via SSDV, Zoho/QuickBooks APIs) are new adapters. No agent
   changes.

4. **Runtime** (`agents/runtime.py`, `store.py`, `worker.py`): agent registry,
   per-tenant config (enabled, send time in IST, data source, channels, recipients,
   options), and run records. Scheduled runs are claimed once per tenant per agent
   per local day under a unique index, so restarts or multiple instances never
   double-send. Failed or stale claims are retried up to 3 attempts. The scheduler
   is an in-process asyncio worker polling every 10 minutes. It re-checks the
   tenant's feature flag before each run. It can be turned off with
   `AGENTS_WORKER_ENABLED=false`.

5. **Guardrail (unchanged from Financial Health / Cash Flow):** every figure is
   computed deterministically. The optional AI note (`AGENTS_AI_*`) receives
   aggregates and deadline titles only, never party names or bill numbers, and
   cannot change a number.

6. **Delivery:** the run is always stored and shown in the app. Email goes out
   through the platform SMTP relay. WhatsApp is **click-to-send** wa.me links in
   v1 (no Business API credentials). An API provider can replace it later inside
   `delivery.py`.

7. **Flag (default off):** `office_ai.agents`, opt-in like `review` and
   `documents`.

## First agent: Morning Brief

The daily brief covers:
- cash and bank, and months of expenses covered;
- money to collect (overdue, due today, due this week);
- money to pay (overdue plus this week, against cash);
- GST/TDS/PF-ESI/advance-tax deadlines from `compliance_calendar.py`;
- deterministic alerts;
- three "today's focus" actions.

Calendar dates are standard due dates. They are labelled "check for extensions"
and kept in one table. Monthly GST filers and composition dealers are supported in
v1. QRMP is not.

## Consequences

- Any business can use agents without migrating its books. That is the go-to-market
  for Tally-heavy SMEs and for CAs who serve them.
- Upload freshness is the user's job. The brief flags data older than 3 days.
- Next agents (Collections, Bill Capture, CA Compliance Cockpit) reuse the same
  snapshot, runtime and delivery. Agents that draft actions will add an
  approval inbox (OfficeMitra proposals) at that point.
