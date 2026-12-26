/**
 * CFO-07 (CVP & Break-Even Analysis) & CFO-08 (Make-or-Buy Decision Support) view.
 * Zero client-side financial arithmetic — all calculations run on the deterministic backend engine.
 */

import { useState } from "react";
import { calculateCvp, calculateMakeOrBuy } from "../lib/apiClient";
import { formatInrExact } from "../lib/format";
import type { CvpAnalysisResponse, MakeOrBuyResponse } from "../types";

export function CostStrategyView({
  token,
  workspaceId,
}: {
  token: string;
  workspaceId: string;
}) {
  const [cvpPrice, setCvpPrice] = useState("");
  const [cvpVar, setCvpVar] = useState("");
  const [cvpFixed, setCvpFixed] = useState("");
  const [cvpUnits, setCvpUnits] = useState("");
  const [cvpRes, setCvpRes] = useState<CvpAnalysisResponse | null>(null);

  const [mobVol, setMobVol] = useState("");
  const [mobMakeFixed, setMobMakeFixed] = useState("");
  const [mobMakeVar, setMobMakeVar] = useState("");
  const [mobBuyPrice, setMobBuyPrice] = useState("");
  const [mobOpp, setMobOpp] = useState("");
  const [mobSetup, setMobSetup] = useState("");
  const [mobAvoid, setMobAvoid] = useState("");
  const [mobRes, setMobRes] = useState<MakeOrBuyResponse | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function runCvp() {
    setBusy(true);
    setError(null);
    try {
      const res = await calculateCvp(token, workspaceId, {
        selling_price_per_unit: cvpPrice,
        variable_cost_per_unit: cvpVar,
        fixed_costs: cvpFixed,
        units_sold: cvpUnits.trim() || undefined,
      });
      setCvpRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "CVP calculation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function runMob() {
    setBusy(true);
    setError(null);
    try {
      const res = await calculateMakeOrBuy(token, workspaceId, {
        volume_units: mobVol,
        make_fixed_cost: mobMakeFixed,
        make_variable_cost_per_unit: mobMakeVar,
        buy_unit_price: mobBuyPrice,
        make_opportunity_cost: mobOpp.trim() || undefined,
        buy_fixed_setup_cost: mobSetup.trim() || undefined,
        avoidable_fixed_cost: mobAvoid.trim() || undefined,
      });
      setMobRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Make-or-buy comparison failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div>
        <h2 className="page-title">Cost &amp; Strategy</h2>
        <p className="page-sub">
          CFO-07 CVP / break-even profitability &amp; CFO-08 make-or-buy decision support (A1–A3 advisory)
        </p>
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          {error}
        </div>
      )}

      <section className="card">
        <div className="toolbar">
          <h3>CVP &amp; Break-Even Analysis (CFO-07)</h3>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn--secondary"
              disabled={busy}
              onClick={() => {
                setCvpPrice("1200.00");
                setCvpVar("720.00");
                setCvpFixed("240000.00");
                setCvpUnits("650");
              }}
            >
              Load Sample
            </button>
            <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void runCvp()}>
              Calculate CVP
            </button>
          </div>
        </div>
        <div className="kpi-grid">
          <label className="field">
            <span>Selling Price / Unit (INR)</span>
            <input type="text" value={cvpPrice} onChange={(e) => setCvpPrice(e.target.value)} placeholder="100.00" />
          </label>
          <label className="field">
            <span>Variable Cost / Unit (INR)</span>
            <input type="text" value={cvpVar} onChange={(e) => setCvpVar(e.target.value)} placeholder="60.00" />
          </label>
          <label className="field">
            <span>Fixed Costs (INR)</span>
            <input type="text" value={cvpFixed} onChange={(e) => setCvpFixed(e.target.value)} placeholder="200000.00" />
          </label>
          <label className="field">
            <span>Units Sold (Optional)</span>
            <input type="text" value={cvpUnits} onChange={(e) => setCvpUnits(e.target.value)} placeholder="Optional" />
          </label>
        </div>
        {cvpRes && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Unit Contribution</span>
                <span className="kpi-value">{formatInrExact(cvpRes.unit_economics.unit_contribution_margin)}</span>
                <span className="caption">CM Ratio: {cvpRes.unit_economics.contribution_margin_ratio_pct ?? "N/A"}%</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Break-Even Units</span>
                <span className="kpi-value">{cvpRes.break_even.break_even_units_ceiling ?? "N/A"}</span>
                <span className="caption">
                  {cvpRes.break_even.break_even_revenue
                    ? `Rev: ${formatInrExact(cvpRes.break_even.break_even_revenue)}`
                    : cvpRes.break_even.reason}
                </span>
              </div>
              {cvpRes.actual_volume_summary && (
                <div className="kpi-card">
                  <span className="kpi-label">Operating Profit</span>
                  <span className="kpi-value">{formatInrExact(cvpRes.actual_volume_summary.operating_profit)}</span>
                  <span className="caption">
                    MoS: {cvpRes.actual_volume_summary.margin_of_safety_pct ?? "N/A"}%
                  </span>
                </div>
              )}
            </div>
            <p className="caption">{cvpRes.disclosure}</p>
          </div>
        )}
      </section>

      <section className="card">
        <div className="toolbar">
          <h3>Make vs. Buy Decision Comparison (CFO-08)</h3>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void runMob()}>
            Compare Options
          </button>
        </div>
        <div className="kpi-grid">
          <label className="field">
            <span>Volume (Units)</span>
            <input type="text" value={mobVol} onChange={(e) => setMobVol(e.target.value)} placeholder="1000" />
          </label>
          <label className="field">
            <span>Make Fixed Cost (INR)</span>
            <input type="text" value={mobMakeFixed} onChange={(e) => setMobMakeFixed(e.target.value)} placeholder="50000.00" />
          </label>
          <label className="field">
            <span>Make Variable / Unit (INR)</span>
            <input type="text" value={mobMakeVar} onChange={(e) => setMobMakeVar(e.target.value)} placeholder="40.00" />
          </label>
          <label className="field">
            <span>Buy Price / Unit (INR)</span>
            <input type="text" value={mobBuyPrice} onChange={(e) => setMobBuyPrice(e.target.value)} placeholder="70.00" />
          </label>
          <label className="field">
            <span>Avoidable Fixed (Opt.)</span>
            <input type="text" value={mobAvoid} onChange={(e) => setMobAvoid(e.target.value)} placeholder="0.00" />
          </label>
          <label className="field">
            <span>Buy Setup Cost (Opt.)</span>
            <input type="text" value={mobSetup} onChange={(e) => setMobSetup(e.target.value)} placeholder="0.00" />
          </label>
          <label className="field">
            <span>Opportunity Cost (Opt.)</span>
            <input type="text" value={mobOpp} onChange={(e) => setMobOpp(e.target.value)} placeholder="0.00" />
          </label>
        </div>
        {mobRes && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Total Make Cost</span>
                <span className="kpi-value">{formatInrExact(mobRes.make_option.total_cost)}</span>
                <span className="caption">Unit: {formatInrExact(mobRes.make_option.effective_unit_cost)}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Total Buy Cost</span>
                <span className="kpi-value">{formatInrExact(mobRes.buy_option.total_cost)}</span>
                <span className="caption">Unit: {formatInrExact(mobRes.buy_option.effective_unit_cost)}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Indicated Option</span>
                <span className="kpi-value">{mobRes.comparison.indicated_option.toUpperCase()}</span>
                <span className="caption">
                  Advantage: {formatInrExact(mobRes.comparison.net_advantage_amount)} | Crossover:{" "}
                  {mobRes.comparison.indifference_volume_units ?? "N/A"} units
                </span>
              </div>
            </div>
            <p className="caption">{mobRes.disclosure}</p>
          </div>
        )}
      </section>
    </div>
  );
}
