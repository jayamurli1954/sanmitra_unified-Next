/**
 * CFO-11 (Concentration HHI & Expected Loss) & CFO-16 (Growth & Enterprise Value) view.
 * Zero client-side financial arithmetic — all calculations run on the deterministic Decimal backend engine.
 */

import { useState } from "react";
import { calculateConcentrationHhi, calculateGrowthValue } from "../lib/apiClient";
import { formatInrExact } from "../lib/format";
import type { ConcentrationHhiResponse, GrowthValueResponse } from "../types";

export function RiskGrowthView({
  token,
  workspaceId,
}: {
  token: string;
  workspaceId: string;
}) {
  const [exposureText, setExposureText] = useState("Alpha Corp, 500000\nBeta Ltd, 300000\nGamma Inc, 200000");
  const [hhiRes, setHhiRes] = useState<ConcentrationHhiResponse | null>(null);

  const [gvInputs, setGvInputs] = useState<Record<string, string>>({
    prior_revenue: "",
    current_revenue: "",
    ebitda: "",
    nopat: "",
    invested_capital: "",
    wacc_pct: "",
    ev_ebitda_multiple: "",
    net_debt: "",
  });
  const [gvRes, setGvRes] = useState<GrowthValueResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function runHhi() {
    setBusy(true);
    setError(null);
    try {
      const exposures = exposureText
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .map((line) => {
          const [counterparty, amount] = line.split(",").map((s) => s.trim());
          return { counterparty: counterparty ?? "", amount: amount ?? "" };
        });
      const res = await calculateConcentrationHhi(token, workspaceId, exposures);
      setHhiRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "HHI calculation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function runGrowthValue() {
    setBusy(true);
    setError(null);
    try {
      const clean: Record<string, string | undefined> = {};
      for (const [k, v] of Object.entries(gvInputs)) {
        if (v.trim()) clean[k] = v.trim();
      }
      const res = await calculateGrowthValue(token, workspaceId, clean);
      setGvRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Growth & valuation calculation failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div>
        <h2 className="page-title">Risk &amp; Growth</h2>
        <p className="page-sub">
          CFO-11 concentration HHI &amp; CFO-16 growth quality / indicative enterprise value
        </p>
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          {error}
        </div>
      )}

      <section className="card">
        <div className="toolbar">
          <h3>Counterparty Concentration HHI (CFO-11)</h3>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void runHhi()}>
            Compute HHI
          </button>
        </div>
        <label className="field">
          <span>One per line: Counterparty, Amount (INR)</span>
          <textarea
            rows={4}
            value={exposureText}
            onChange={(e) => setExposureText(e.target.value)}
          />
        </label>
        {hhiRes && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Total Eligible Exposure</span>
                <span className="kpi-value">{formatInrExact(hhiRes.total_eligible_exposure)}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">HHI (0–1 scale)</span>
                <span className="kpi-value">{hhiRes.hhi_unit ?? "N/A"}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">HHI (0–10000 scale)</span>
                <span className="kpi-value">{hhiRes.hhi_10000 ?? "N/A"}</span>
              </div>
            </div>
            {hhiRes.disclosure && <p className="caption">{hhiRes.disclosure}</p>}
          </div>
        )}
      </section>

      <section className="card">
        <div className="toolbar">
          <h3>Growth Quality &amp; Indicative Value (CFO-16)</h3>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void runGrowthValue()}>
            Evaluate Growth
          </button>
        </div>
        <div className="kpi-grid">
          {Object.entries(gvInputs).map(([key, val]) => (
            <label key={key} className="field">
              <span>{key.replace(/_/g, " ")}</span>
              <input
                type="text"
                value={val}
                onChange={(e) => setGvInputs((prev) => ({ ...prev, [key]: e.target.value }))}
                placeholder="Optional"
              />
            </label>
          ))}
        </div>
        {gvRes && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Revenue Growth</span>
                <span className="kpi-value">{gvRes.growth_metrics.revenue_growth_pct ?? "N/A"}%</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">ROIC</span>
                <span className="kpi-value">{gvRes.growth_metrics.roic_pct ?? "N/A"}%</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Economic Profit</span>
                <span className="kpi-value">
                  {gvRes.growth_metrics.economic_profit ? formatInrExact(gvRes.growth_metrics.economic_profit) : "N/A"}
                </span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Indicative EV</span>
                <span className="kpi-value">
                  {gvRes.indicative_valuation.indicative_enterprise_value
                    ? formatInrExact(gvRes.indicative_valuation.indicative_enterprise_value)
                    : "N/A"}
                </span>
              </div>
            </div>
            <p className="caption">{gvRes.disclosure}</p>
          </div>
        )}
      </section>
    </div>
  );
}
