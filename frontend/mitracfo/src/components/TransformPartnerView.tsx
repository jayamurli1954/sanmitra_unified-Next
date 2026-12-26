/**
 * CFO-14 (Finance Process Transformation ROI) & CFO-15 (Business Partnering Scorecard) view.
 * Zero client-side financial arithmetic — all calculations run on the deterministic backend engine.
 */

import { useState } from "react";
import { calculatePartneringScorecard, calculateTransformationRoi } from "../lib/apiClient";
import { formatInrExact } from "../lib/format";
import type { PartneringScorecardResponse, TransformationRoiResponse } from "../types";

export function TransformPartnerView({
  token,
  workspaceId,
}: {
  token: string;
  workspaceId: string;
}) {
  const [roiInputs, setRoiInputs] = useState<Record<string, string>>({
    baseline_close_days: "",
    target_close_days: "",
    manual_hours_per_month: "",
    automation_hours_saved_per_month: "",
    hourly_rate: "",
    implementation_cost: "",
    recurring_monthly_cost: "",
  });
  const [roiRes, setRoiRes] = useState<TransformationRoiResponse | null>(null);

  const [dept, setDept] = useState("Sales");
  const [metricName, setMetricName] = useState("Monthly Bookings");
  const [direction, setDirection] = useState<"higher_is_better" | "lower_is_better">("higher_is_better");
  const [targetVal, setTargetVal] = useState("");
  const [actualVal, setActualVal] = useState("");
  const [cardRes, setCardRes] = useState<PartneringScorecardResponse | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function runRoi() {
    setBusy(true);
    setError(null);
    try {
      const clean: Record<string, string | undefined> = {};
      for (const [k, v] of Object.entries(roiInputs)) {
        if (v.trim()) clean[k] = v.trim();
      }
      const res = await calculateTransformationRoi(token, workspaceId, clean);
      setRoiRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Transformation ROI calculation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function runScorecard() {
    setBusy(true);
    setError(null);
    try {
      const res = await calculatePartneringScorecard(token, workspaceId, [
        {
          department: dept,
          metric_name: metricName,
          direction,
          target_value: targetVal,
          actual_value: actualVal,
        },
      ]);
      setCardRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scorecard evaluation failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div>
        <h2 className="page-title">Transform &amp; Partner</h2>
        <p className="page-sub">
          CFO-14 process transformation ROI &amp; CFO-15 functional business partnering scorecard
        </p>
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          {error}
        </div>
      )}

      <section className="card">
        <div className="toolbar">
          <h3>Finance Process Transformation ROI (CFO-14)</h3>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void runRoi()}>
            Evaluate ROI
          </button>
        </div>
        <div className="kpi-grid">
          {Object.entries(roiInputs).map(([key, val]) => (
            <label key={key} className="field">
              <span>{key.replace(/_/g, " ")}</span>
              <input
                type="text"
                value={val}
                onChange={(e) => setRoiInputs((prev) => ({ ...prev, [key]: e.target.value }))}
                placeholder="Optional"
              />
            </label>
          ))}
        </div>
        {roiRes && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Close Cycle Reduction</span>
                <span className="kpi-value">{roiRes.close_cycle.reduction_days ?? "N/A"} days</span>
                <span className="caption">{roiRes.close_cycle.reduction_pct ?? "N/A"}%</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Est. Monthly Capacity Value</span>
                <span className="kpi-value">
                  {roiRes.capacity_and_roi.estimated_monthly_capacity_value
                    ? formatInrExact(roiRes.capacity_and_roi.estimated_monthly_capacity_value)
                    : "N/A"}
                </span>
                <span className="caption">Not realised payroll cash saving</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Est. Payback</span>
                <span className="kpi-value">{roiRes.capacity_and_roi.estimated_payback_months ?? "N/A"} mos</span>
                <span className="caption">{roiRes.capacity_and_roi.payback_reason ?? "Based on net capacity value"}</span>
              </div>
            </div>
            <p className="caption">{roiRes.disclosure}</p>
          </div>
        )}
      </section>

      <section className="card">
        <div className="toolbar">
          <h3>Business Partnering Scorecard (CFO-15)</h3>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void runScorecard()}>
            Evaluate Metric
          </button>
        </div>
        <div className="kpi-grid">
          <label className="field">
            <span>Department</span>
            <input type="text" value={dept} onChange={(e) => setDept(e.target.value)} />
          </label>
          <label className="field">
            <span>Metric</span>
            <input type="text" value={metricName} onChange={(e) => setMetricName(e.target.value)} />
          </label>
          <label className="field">
            <span>Direction</span>
            <select value={direction} onChange={(e) => setDirection(e.target.value as "higher_is_better" | "lower_is_better")}>
              <option value="higher_is_better">Higher is better</option>
              <option value="lower_is_better">Lower is better</option>
            </select>
          </label>
          <label className="field">
            <span>Target</span>
            <input type="text" value={targetVal} onChange={(e) => setTargetVal(e.target.value)} placeholder="100000.00" />
          </label>
          <label className="field">
            <span>Actual</span>
            <input type="text" value={actualVal} onChange={(e) => setActualVal(e.target.value)} placeholder="110000.00" />
          </label>
        </div>
        {cardRes && cardRes.metrics[0] && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Favourable Variance</span>
                <span className="kpi-value">{cardRes.metrics[0].favourable_variance}</span>
                <span className="caption">{cardRes.metrics[0].variance_pct ?? "N/A"}%</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Status</span>
                <span className="kpi-value">{cardRes.metrics[0].status.toUpperCase()}</span>
              </div>
            </div>
            <p className="caption">{cardRes.disclosure}</p>
          </div>
        )}
      </section>
    </div>
  );
}
