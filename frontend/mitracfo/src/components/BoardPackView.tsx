/**
 * CFO-13 Executive Board Pack view — unifies snapshot financials, 13-week liquidity,
 * CFO-17 early warnings, and CFO-18 action tracker summary with Markdown export.
 */

import { useCallback, useEffect, useState } from "react";
import { fetchBoardPack } from "../lib/apiClient";
import { formatInrExact, sanitizeExportFilename } from "../lib/format";
import type { BoardPackResponse } from "../types";

export function BoardPackView({
  token,
  workspaceId,
  uploadId,
}: {
  token: string;
  workspaceId: string;
  uploadId: string;
}) {
  const [pack, setPack] = useState<BoardPackResponse | null>(null);
  const [buffer, setBuffer] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchBoardPack(token, workspaceId, uploadId, buffer.trim() || undefined);
      setPack(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Executive Board Pack.");
    } finally {
      setLoading(false);
    }
  }, [token, workspaceId, uploadId, buffer]);

  useEffect(() => {
    void load();
  }, [token, workspaceId, uploadId]); // eslint-disable-line react-hooks/exhaustive-deps

  function handleDownloadMd() {
    if (!pack) return;
    const lin = pack.lineage;
    const fname = sanitizeExportFilename(`sanmitra_board_pack_${lin.company_id}_${lin.as_of_date}_v${lin.upload_version}.md`);
    const blob = new Blob([pack.markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    setNotice(`Downloaded ${fname}. Exported packs leave AgentCloud's memory-only boundary.`);
  }

  return (
    <div className="stack">
      <div className="toolbar">
        <div>
          <h2 className="page-title">Executive Board Pack</h2>
          <p className="page-sub">
            CFO-13 unified management pack (snapshot + CFO-04 liquidity + CFO-17 warnings + CFO-18 actions)
          </p>
        </div>
        <div className="btn-row">
          <input
            type="text"
            value={buffer}
            onChange={(e) => setBuffer(e.target.value)}
            placeholder="Buffer (INR)"
            aria-label="Minimum cash buffer"
          />
          <button type="button" className="btn btn--secondary" disabled={loading} onClick={() => void load()}>
            Refresh
          </button>
          <button type="button" className="btn btn--primary" disabled={!pack} onClick={handleDownloadMd}>
            Download Markdown
          </button>
        </div>
      </div>

      {notice && (
        <div className="banner banner--info" role="status" aria-live="polite">
          {notice}
        </div>
      )}
      {error && (
        <div className="banner banner--error" role="alert">
          {error}
        </div>
      )}

      {pack && (
        <>
          <section className="kpi-grid">
            <div className="kpi-card">
              <span className="kpi-label">Reported Cash &amp; Bank</span>
              <span className="kpi-value">{formatInrExact(pack.executive_summary.reported_cash_and_bank)}</span>
              <span className="caption">Net Trade: {formatInrExact(pack.executive_summary.net_trade_exposure)}</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Min 13-Wk Projected Cash</span>
              <span className="kpi-value">{formatInrExact(pack.treasury_summary.minimum_projected_cash)}</span>
              <span className="caption">
                Week {pack.treasury_summary.minimum_projected_cash_week ?? "—"} &middot; Peak Gap:{" "}
                {formatInrExact(pack.treasury_summary.peak_buffer_gap)}
              </span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Active Warnings (CFO-17)</span>
              <span className="kpi-value">{pack.warnings_summary.active}</span>
              <span className="caption">High/Critical: {pack.warnings_summary.high_or_critical}</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Open Actions (CFO-18)</span>
              <span className="kpi-value">{pack.actions_summary.open}</span>
              <span className="caption">
                Overdue: {pack.actions_summary.overdue} &middot; Unknown Due:{" "}
                {pack.actions_summary.due_date_unknown_open}
              </span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Compliance (CFO-12)</span>
              <span className="kpi-value">{pack.compliance_summary.open}</span>
              <span className="caption">
                Overdue: {pack.compliance_summary.confirmed_overdue} &middot; Unknown Due:{" "}
                {pack.compliance_summary.due_date_unknown_open}
              </span>
            </div>
          </section>

          <section className="card">
            <h3>Reconciliation &amp; Governance Disclosure</h3>
            <p className="card-sub">
              AR: {pack.executive_summary.ar_reconciliation_status} &middot; AP:{" "}
              {pack.executive_summary.ap_reconciliation_status} &middot; Due Date Unknown AR:{" "}
              {formatInrExact(pack.executive_summary.receivables_due_unknown_total)} &middot; AP:{" "}
              {formatInrExact(pack.executive_summary.payables_due_unknown_total)}
            </p>
            <p className="caption">{pack.disclosure}</p>
          </section>
        </>
      )}
    </div>
  );
}
