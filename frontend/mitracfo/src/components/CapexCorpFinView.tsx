/**
 * CFO-09 (CapEx & Investment Appraisal) & CFO-10 (Corporate Finance) view.
 * Zero client-side financial arithmetic — all calculations run on the deterministic Decimal backend engine.
 */

import { useState } from "react";
import { calculateCapexAppraisal, calculateCorpFinSummary } from "../lib/apiClient";
import { formatInrExact } from "../lib/format";
import type { CapexAppraisalResponse, CorpFinSummaryResponse } from "../types";

export function CapexCorpFinView({
  token,
  workspaceId,
}: {
  token: string;
  workspaceId: string;
}) {
  const [outlay, setOutlay] = useState("");
  const [rate, setRate] = useState("");
  const [flowsCsv, setFlowsCsv] = useState("");
  const [terminal, setTerminal] = useState("");
  const [capex, setCapex] = useState<CapexAppraisalResponse | null>(null);

  const [cfInputs, setCfInputs] = useState<Record<string, string>>({
    cash_available_for_debt_service: "",
    principal_due: "",
    interest_due: "",
    equity_value: "",
    debt_value: "",
    cost_of_equity_pct: "",
    pre_tax_cost_of_debt_pct: "",
    effective_tax_rate_pct: "",
    committed_facility_limit: "",
    drawn_amount: "",
  });
  const [cfRes, setCfRes] = useState<CorpFinSummaryResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function runCapex() {
    setBusy(true);
    setError(null);
    try {
      const cash_flows = flowsCsv
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await calculateCapexAppraisal(token, workspaceId, {
        initial_outlay: outlay,
        discount_rate_pct: rate,
        cash_flows,
        terminal_net_cash: terminal.trim() || undefined,
      });
      setCapex(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "CapEx appraisal failed.");
    } finally {
      setBusy(false);
    }
  }

  async function runCorpFin() {
    setBusy(true);
    setError(null);
    try {
      const clean: Record<string, string | undefined> = {};
      for (const [k, v] of Object.entries(cfInputs)) {
        if (v.trim()) clean[k] = v.trim();
      }
      const res = await calculateCorpFinSummary(token, workspaceId, clean);
      setCfRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Corporate finance calculation failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div>
        <h2 className="page-title">CapEx &amp; Corporate Finance</h2>
        <p className="page-sub">
          CFO-09 NPV / IRR / Payback appraisal &amp; CFO-10 DSCR / WACC / facility headroom
        </p>
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          {error}
        </div>
      )}

      <section className="card">
        <div className="toolbar">
          <h3>CapEx &amp; Investment Appraisal (CFO-09)</h3>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn--secondary"
              disabled={busy}
              onClick={() => {
                setOutlay("500000.00");
                setRate("12.00");
                setFlowsCsv("180000, 210000, 240000, 220000");
                setTerminal("50000.00");
              }}
            >
              Load Sample
            </button>
            <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void runCapex()}>
              Evaluate Project
            </button>
          </div>
        </div>
        <div className="kpi-grid">
          <label className="field">
            <span>Initial Outlay (INR)</span>
            <input type="text" value={outlay} onChange={(e) => setOutlay(e.target.value)} placeholder="100000.00" />
          </label>
          <label className="field">
            <span>Discount Rate (%)</span>
            <input type="text" value={rate} onChange={(e) => setRate(e.target.value)} placeholder="10.00" />
          </label>
          <label className="field">
            <span>Cash Flows (comma-sep)</span>
            <input type="text" value={flowsCsv} onChange={(e) => setFlowsCsv(e.target.value)} placeholder="40000, 40000, 40000" />
          </label>
          <label className="field">
            <span>Terminal Net Cash (Opt.)</span>
            <input type="text" value={terminal} onChange={(e) => setTerminal(e.target.value)} placeholder="0.00" />
          </label>
        </div>
        {capex && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">NPV</span>
                <span className="kpi-value">{formatInrExact(capex.metrics.npv)}</span>
                <span className="caption">PI: {capex.metrics.profitability_index ?? "N/A"}x</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">IRR</span>
                <span className="kpi-value">{capex.metrics.irr_pct ? `${capex.metrics.irr_pct}%` : "N/A"}</span>
                <span className="caption">{capex.metrics.irr_reason ?? "Single sign-change verified"}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Payback (Simple / Disc.)</span>
                <span className="kpi-value">
                  {capex.metrics.simple_payback_periods ?? "N/A"} / {capex.metrics.discounted_payback_periods ?? "N/A"}
                </span>
                <span className="caption">periods</span>
              </div>
            </div>
            <p className="caption">{capex.disclosure}</p>
          </div>
        )}
      </section>

      <section className="card">
        <div className="toolbar">
          <h3>Debt Service, WACC &amp; Headroom (CFO-10)</h3>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void runCorpFin()}>
            Compute Summary
          </button>
        </div>
        <div className="kpi-grid">
          {Object.entries(cfInputs).map(([key, val]) => (
            <label key={key} className="field">
              <span>{key.replace(/_/g, " ")}</span>
              <input
                type="text"
                value={val}
                onChange={(e) => setCfInputs((prev) => ({ ...prev, [key]: e.target.value }))}
                placeholder="Optional"
              />
            </label>
          ))}
        </div>
        {cfRes && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">DSCR</span>
                <span className="kpi-value">{cfRes.debt_service.dscr ? `${cfRes.debt_service.dscr}x` : "N/A"}</span>
                <span className="caption">
                  {cfRes.debt_service.total_debt_service
                    ? `Service: ${formatInrExact(cfRes.debt_service.total_debt_service)}`
                    : cfRes.debt_service.reason}
                </span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">WACC</span>
                <span className="kpi-value">{cfRes.wacc.wacc_pct ? `${cfRes.wacc.wacc_pct}%` : "N/A"}</span>
                <span className="caption">{cfRes.wacc.reason ?? "Explicit inputs supplied"}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Undrawn Headroom</span>
                <span className="kpi-value">
                  {cfRes.facility_headroom.undrawn_headroom
                    ? formatInrExact(cfRes.facility_headroom.undrawn_headroom)
                    : "N/A"}
                </span>
                <span className="caption">
                  {cfRes.facility_headroom.overdrawn_by && cfRes.facility_headroom.overdrawn_by !== "0.00"
                    ? `Overdrawn by ${formatInrExact(cfRes.facility_headroom.overdrawn_by)}`
                    : "Not existing settled cash"}
                </span>
              </div>
            </div>
            <p className="caption">{cfRes.disclosure}</p>
          </div>
        )}
      </section>
    </div>
  );
}
