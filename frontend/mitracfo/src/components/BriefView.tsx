/**
 * 12-section structured CFO Business Brief rendered strictly via React JSX text nodes (FE-06, FE-08, FE-F06).
 * Zero dangerouslySetInnerHTML, zero custom Markdown parser.
 * Exports revalidate active authorization before copying, downloading UTF-8 .md, or printing.
 */

import { useState } from "react";
import { formatInrExact, formatPctExact, reconLabel, sanitizeExportFilename } from "../lib/format";
import type { BusinessBriefResponse, SideIntelligence } from "../types";

function ConcentrationLine({ side, label }: { side: SideIntelligence; label: string }) {
  const c = side.concentration;
  if (c.top_1_share_pct === null) {
    return <li>{label} Concentration: N/A (zero outstanding balance)</li>;
  }
  const top = c.top_parties[0] ?? null;
  return (
    <li>
      {label} Concentration: Top-1 {formatPctExact(c.top_1_share_pct)} | Top-3 {formatPctExact(c.top_3_share_pct)} | Top-5{" "}
      {formatPctExact(c.top_5_share_pct)}
      {top && (
        <>
          {" "}| Largest: <strong>{top.party}</strong> ({formatInrExact(top.amount)}, {formatPctExact(top.share_pct)})
        </>
      )}
    </li>
  );
}

export function BriefView({
  brief,
  onBeforeExport,
}: {
  brief: BusinessBriefResponse;
  onBeforeExport: () => Promise<boolean>;
}) {
  const [notice, setNotice] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const intel = brief.intelligence;
  const lin = intel.lineage;
  const dq = intel.data_quality;
  const h7 = intel.cash_and_liquidity.horizons["7d"];
  const ar = intel.receivables;
  const ap = intel.payables;

  async function handleCopy() {
    setExporting(true);
    try {
      const ok = await onBeforeExport();
      if (!ok) {
        setNotice("Export blocked because access or snapshot context changed.");
        return;
      }
      await navigator.clipboard.writeText(brief.plain_text);
      setNotice("Plain-text brief copied. Note: copied data leaves AgentCloud's memory-only boundary.");
    } catch {
      setNotice("Clipboard permission unavailable in this browser context.");
    } finally {
      setExporting(false);
    }
  }

  async function handleDownloadMd() {
    setExporting(true);
    try {
      const ok = await onBeforeExport();
      if (!ok) {
        setNotice("Export blocked because access or snapshot context changed.");
        return;
      }
      const fname = sanitizeExportFilename(`sanmitra_cfo_brief_${lin.company_id}_${lin.as_of_date}_v${lin.upload_version}.md`);
      const blob = new Blob([brief.markdown], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setNotice(`Downloaded ${fname}. Exported reports leave AgentCloud's memory-only boundary.`);
    } finally {
      setExporting(false);
    }
  }

  async function handlePrint() {
    setExporting(true);
    try {
      const ok = await onBeforeExport();
      if (!ok) {
        setNotice("Print blocked because access or snapshot context changed.");
        return;
      }
      setNotice("Opening browser print / Save-as-PDF view.");
      window.print();
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="brief-wrap">
      <div className="toolbar no-print">
        <div>
          <h2 className="page-title">CFO Business Brief</h2>
          <p className="page-sub">
            12-section deterministic report &middot; {lin.company_name} &middot; As of {lin.as_of_date}
          </p>
        </div>
        <div className="btn-row">
          <button type="button" className="btn btn--secondary" disabled={exporting} onClick={handleCopy}>
            Copy Plain Text
          </button>
          <button type="button" className="btn btn--secondary" disabled={exporting} onClick={handleDownloadMd}>
            Download Markdown
          </button>
          <button type="button" className="btn btn--primary" disabled={exporting} onClick={handlePrint}>
            Print / Save PDF
          </button>
        </div>
      </div>

      {notice && (
        <div className="banner banner--info no-print" role="status" aria-live="polite">
          {notice}
        </div>
      )}

      <p className="caption no-print">
        Confidentiality notice: Copied, downloaded, or printed briefs leave AgentCloud&apos;s controlled memory-only environment.
      </p>

      <article className="card brief-doc">
        <header className="brief-header">
          <img src="/officemitra-virtual-cfo-logo.jpg" alt="OfficeMitra Virtual CFO" className="brief-logo" />
          <div>
            <p className="eyebrow">OFFICEMITRA VIRTUAL CFO &middot; BUSINESS BRIEF</p>
            <h3>{lin.company_name}</h3>
            <p className="card-sub">
              Company ID: {lin.company_id} &middot; FY Start: {lin.financial_year_start ?? "Not provided"} &middot; Reporting Date: {lin.as_of_date} &middot; Evaluation Date: {lin.evaluation_date} &middot; Currency: {lin.currency}
            </p>
          </div>
        </header>

        <section className="brief-sec">
          <h4>1. Executive Financial Summary</h4>
          <ul className="brief-list">
            <li>Reported Cash &amp; Bank: <strong>{formatInrExact(intel.cash_and_liquidity.reported_cash_and_bank)}</strong></li>
            <li>Total Receivables: <strong>{formatInrExact(ar.total_outstanding)}</strong> (Confirmed Overdue: {formatInrExact(ar.confirmed_overdue.total)})</li>
            <li>Total Payables: <strong>{formatInrExact(ap.total_outstanding)}</strong> (Confirmed Overdue: {formatInrExact(ap.confirmed_overdue.total)})</li>
            <li>Net Trade Exposure (AR &minus; AP): <strong>{formatInrExact(intel.working_capital_exposure.net_trade_exposure)}</strong></li>
          </ul>
        </section>

        <section className="brief-sec">
          <h4>2. Data Quality &amp; Reconciliation</h4>
          <ul className="brief-list">
            <li>Receivables Reconciliation: {reconLabel(dq.ar_reconciliation_status)}</li>
            <li>Payables Reconciliation: {reconLabel(dq.ap_reconciliation_status)}</li>
            <li>Historical Staleness (vs evaluation date {lin.evaluation_date}): {dq.historical_staleness_days} day(s)</li>
            <li>Current Staleness (vs UTC {lin.utc_current_date}): {dq.current_staleness_days} day(s)</li>
            <li>
              Evaluation Mode:{" "}
              {dq.is_historical_eval_override
                ? `Historical evaluation override active (selected ${lin.evaluation_date} vs current UTC ${lin.utc_current_date}).`
                : `Evaluated at current UTC date (${lin.utc_current_date}).`}
              {dq.is_currently_future_dated_snapshot ? " Future-dated snapshot relative to current UTC date." : ""}
            </li>
            <li>{dq.reconciliation_note}</li>
          </ul>
        </section>

        <section className="brief-sec">
          <h4>3. Cash &amp; 7-Day Liquidity</h4>
          <ul className="brief-list">
            <li>Identified 7d Obligations (Overdue + Due Today + Next 7d): <strong>{formatInrExact(h7.identified_obligations)}</strong></li>
            <li>Scheduled 7d Receivables (not guaranteed inflows): {formatInrExact(h7.scheduled_receivables_in_horizon)}</li>
            <li>Cash Coverage (7d): {formatPctExact(h7.cash_coverage_pct, "N/A (zero obligations)")}</li>
            <li>Indicative 7d Funding Gap: <strong>{formatInrExact(h7.indicative_funding_gap)}</strong></li>
          </ul>
        </section>

        <section className="brief-sec">
          <h4>4. Receivables Intelligence</h4>
          <ul className="brief-list">
            <li>Confirmed Overdue: {formatInrExact(ar.confirmed_overdue.total)} ({ar.confirmed_overdue.count} item(s))</li>
            <li>Due Today: {formatInrExact(ar.due_today.total)} ({ar.due_today.count} item(s))</li>
            <li>Not Yet Due: {formatInrExact(ar.not_yet_due.total)} ({ar.not_yet_due.count} item(s))</li>
            <li>Due Date Unknown (excluded from overdue): {formatInrExact(ar.due_date_unknown.total)} ({ar.due_date_unknown.count} item(s))</li>
            <li>Confirmed Aging: 1&ndash;30d {formatInrExact(ar.aging_buckets["1_30"].total)} | 31&ndash;60d {formatInrExact(ar.aging_buckets["31_60"].total)} | 61&ndash;90d {formatInrExact(ar.aging_buckets["61_90"].total)} | 91+d {formatInrExact(ar.aging_buckets["91_plus"].total)}</li>
            <ConcentrationLine side={ar} label="Customer" />
          </ul>
        </section>

        <section className="brief-sec">
          <h4>5. Payables Intelligence</h4>
          <ul className="brief-list">
            <li>Confirmed Overdue: {formatInrExact(ap.confirmed_overdue.total)} ({ap.confirmed_overdue.count} item(s))</li>
            <li>Due Today: {formatInrExact(ap.due_today.total)} ({ap.due_today.count} item(s))</li>
            <li>Not Yet Due: {formatInrExact(ap.not_yet_due.total)} ({ap.not_yet_due.count} item(s))</li>
            <li>Due Date Unknown (excluded from overdue): {formatInrExact(ap.due_date_unknown.total)} ({ap.due_date_unknown.count} item(s))</li>
            <li>Confirmed Aging: 1&ndash;30d {formatInrExact(ap.aging_buckets["1_30"].total)} | 31&ndash;60d {formatInrExact(ap.aging_buckets["31_60"].total)} | 61&ndash;90d {formatInrExact(ap.aging_buckets["61_90"].total)} | 91+d {formatInrExact(ap.aging_buckets["91_plus"].total)}</li>
            <ConcentrationLine side={ap} label="Supplier" />
          </ul>
        </section>

        <section className="brief-sec">
          <h4>6. Working Capital Exposure</h4>
          <p>{formatInrExact(intel.working_capital_exposure.net_trade_exposure)} &mdash; {intel.working_capital_exposure.note}</p>
        </section>

        <section className="brief-sec">
          <h4>7. FYTD Performance</h4>
          {intel.fytd_performance.available ? (
            <ul className="brief-list">
              <li>Income FYTD: {formatInrExact(intel.fytd_performance.income_fytd)}</li>
              <li>Expense FYTD: {formatInrExact(intel.fytd_performance.expense_fytd)}</li>
              <li>Indicative Surplus/Deficit: <strong>{formatInrExact(intel.fytd_performance.indicative_surplus_deficit)}</strong> ({intel.fytd_performance.label})</li>
            </ul>
          ) : (
            <p>{intel.fytd_performance.label}</p>
          )}
        </section>

        <section className="brief-sec">
          <h4>8. Statutory Exposure</h4>
          <ul className="brief-list">
            <li>Reported GST Payable: {formatInrExact(intel.statutory_exposure.gst_payable)}</li>
            <li>GST Registration Type: {intel.statutory_exposure.gst_registration_type ?? "Not provided"}</li>
          </ul>
        </section>

        <section className="brief-sec">
          <h4>9. Risk Indicators</h4>
          <ul className="brief-list">
            {intel.risks.map((r) => (
              <li key={r.code}>
                <span className={`badge badge--${r.severity}`}>{r.severity.toUpperCase()}</span>{" "}
                <strong>{r.code}</strong>: {r.explanation}
              </li>
            ))}
          </ul>
        </section>

        <section className="brief-sec">
          <h4>10. Prioritized Management Actions</h4>
          <ul className="brief-list">
            {intel.management_actions.map((a) => (
              <li key={a.code}>
                <span className={`badge badge--${a.priority}`}>{a.priority.toUpperCase()}</span>{" "}
                <strong>{a.code}</strong>: {a.action}
              </li>
            ))}
          </ul>
        </section>

        <section className="brief-sec">
          <h4>11. Limitations &amp; Excluded Metrics</h4>
          <ul className="brief-list">
            <li>{intel.cash_and_liquidity.disclaimer}</li>
            <li>{dq.unsupported_transactions_note}</li>
            <li>{intel.accuracy_disclosure}</li>
          </ul>
        </section>

        <section className="brief-sec">
          <h4>12. Lineage</h4>
          <ul className="brief-list mono-small">
            <li>Workspace ID: {lin.workspace_id} | Upload ID: {lin.upload_id} (v{lin.upload_version})</li>
            <li>SHA-256: {lin.content_sha256} | Reporting Date: {lin.as_of_date} | FY Start: {lin.financial_year_start ?? "Not provided"} | Eval Date: {lin.evaluation_date} | UTC Current: {lin.utc_current_date}</li>
            <li>Versions: contract {lin.contract_version}, parser {lin.parser_version}, engine {lin.intelligence_engine_version}, risk {lin.risk_policy_version}, brief {lin.business_brief_version}</li>
          </ul>
        </section>
      </article>
    </div>
  );
}
