/**
 * CFO-04 (13-Week Cash Ladder & 30/60/90-Day Outlook) & CFO-05 (Working Capital Cycle) view.
 * Zero client-side financial arithmetic — all calculations come from the deterministic backend engine.
 */

import { useCallback, useEffect, useState } from "react";
import { fetchTreasuryWorkingCapital } from "../lib/apiClient";
import { formatInrExact } from "../lib/format";
import type { TreasuryWorkingCapitalResponse } from "../types";
import { TreasuryLadderChart } from "./Charts";

export function TreasuryWcView({
  token,
  workspaceId,
  uploadId,
}: {
  token: string;
  workspaceId: string;
  uploadId: string;
}) {
  const [data, setData] = useState<TreasuryWorkingCapitalResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [buffer, setBuffer] = useState("");
  const [periodDays, setPeriodDays] = useState("365");
  const [creditSales, setCreditSales] = useState("");
  const [creditPurchases, setCreditPurchases] = useState("");
  const [cogs, setCogs] = useState("");
  const [inventory, setInventory] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchTreasuryWorkingCapital(token, workspaceId, uploadId, {
        minimum_cash_buffer: buffer.trim() || undefined,
        period_days: Number(periodDays) || 365,
        annual_credit_sales: creditSales.trim() || undefined,
        annual_credit_purchases: creditPurchases.trim() || undefined,
        annual_cogs: cogs.trim() || undefined,
        inventory_value: inventory.trim() || undefined,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load treasury and working capital data.");
    } finally {
      setLoading(false);
    }
  }, [token, workspaceId, uploadId, buffer, periodDays, creditSales, creditPurchases, cogs, inventory]);

  useEffect(() => {
    void load();
  }, [token, workspaceId, uploadId]); // eslint-disable-line react-hooks/exhaustive-deps

  const tr = data?.treasury_cfo04;
  const wc = data?.working_capital_cfo05;

  return (
    <div className="stack">
      <div className="toolbar">
        <div>
          <h2 className="page-title">Treasury &amp; Working Capital</h2>
          <p className="page-sub">
            CFO-04 13-week rolling cash ladder &amp; 30/60/90 outlook &middot; CFO-05 DSO/DPO/DIO/CCC
          </p>
        </div>
        <button type="button" className="btn btn--primary" disabled={loading} onClick={() => void load()}>
          Recalculate
        </button>
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          {error}
        </div>
      )}

      <section className="card">
        <h3>Optional Comparators (Never Invented)</h3>
        <p className="caption">
          Supply compatible positive figures to compute DSO, DPO, DIO, CCC, or a minimum cash buffer test.
          Blank inputs remain unavailable.
        </p>
        <div className="kpi-grid">
          <label className="field">
            <span>Minimum Cash Buffer (INR)</span>
            <input type="text" value={buffer} onChange={(e) => setBuffer(e.target.value)} placeholder="0.00" />
          </label>
          <label className="field">
            <span>Period Days</span>
            <input type="number" min={1} max={366} value={periodDays} onChange={(e) => setPeriodDays(e.target.value)} />
          </label>
          <label className="field">
            <span>Credit Sales (INR)</span>
            <input type="text" value={creditSales} onChange={(e) => setCreditSales(e.target.value)} placeholder="Optional" />
          </label>
          <label className="field">
            <span>Credit Purchases (INR)</span>
            <input type="text" value={creditPurchases} onChange={(e) => setCreditPurchases(e.target.value)} placeholder="Optional" />
          </label>
          <label className="field">
            <span>COGS (INR)</span>
            <input type="text" value={cogs} onChange={(e) => setCogs(e.target.value)} placeholder="Optional" />
          </label>
          <label className="field">
            <span>Inventory Value (INR)</span>
            <input type="text" value={inventory} onChange={(e) => setInventory(e.target.value)} placeholder="Optional" />
          </label>
        </div>
      </section>

      {tr && wc && (
        <>
          <section className="kpi-grid" aria-label="Treasury and working capital summary">
            <div className="kpi-card">
              <span className="kpi-label">Min 13-Wk Projected Cash</span>
              <span className="kpi-value">{formatInrExact(tr.minimum_projected_cash)}</span>
              <span className="caption">Week {tr.minimum_projected_cash_week ?? "—"}</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Peak Buffer Gap</span>
              <span className="kpi-value">{formatInrExact(tr.peak_buffer_gap)}</span>
              <span className="caption">
                {tr.earliest_buffer_breach_week ? `First breach: W${tr.earliest_buffer_breach_week}` : "No breach"}
              </span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">DSO / DPO / DIO (days)</span>
              <span className="kpi-value">
                {wc.dso.days ?? "N/A"} / {wc.dpo.days ?? "N/A"} / {wc.dio.days ?? "N/A"}
              </span>
              <span className="caption">CCC: {wc.cash_conversion_cycle_days ?? "N/A"} days</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Net Trade Working Capital</span>
              <span className="kpi-value">{formatInrExact(wc.net_trade_working_capital)}</span>
              <span className="caption">{wc.inventory_included_in_ntwc ? "AR + Inv − AP" : "AR − AP (no inventory)"}</span>
            </div>
          </section>

          <TreasuryLadderChart weeks={tr.rolling_13_week_ladder} />

          <section className="card">
            <h3>13-Week Direct Cash-Flow Ladder (CFO-04)</h3>
            <p className="caption">{tr.disclosure}</p>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Week</th>
                    <th>Window</th>
                    <th>Opening Cash</th>
                    <th>Scheduled AR</th>
                    <th>Confirmed AP</th>
                    <th>Net Flow</th>
                    <th>Closing Cash</th>
                    <th>Buffer Gap</th>
                  </tr>
                </thead>
                <tbody>
                  {tr.rolling_13_week_ladder.map((w) => (
                    <tr key={w.week_number}>
                      <td>W{w.week_number}</td>
                      <td>
                        {w.start_date} – {w.end_date}
                      </td>
                      <td>{formatInrExact(w.opening_cash)}</td>
                      <td>{formatInrExact(w.scheduled_receivables)}</td>
                      <td>{formatInrExact(w.confirmed_payables)}</td>
                      <td>{formatInrExact(w.net_cash_flow)}</td>
                      <td>
                        <strong>{formatInrExact(w.closing_cash)}</strong>
                      </td>
                      <td>{w.breaches_buffer ? formatInrExact(w.buffer_gap) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="card">
            <h3>30 / 60 / 90-Day Non-Overlapping Outlook</h3>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Side</th>
                    <th>Overdue</th>
                    <th>Due Today</th>
                    <th>1–30d</th>
                    <th>31–60d</th>
                    <th>61–90d</th>
                    <th>91+d</th>
                    <th>Due Date Unknown</th>
                  </tr>
                </thead>
                <tbody>
                  {(["receivables", "payables"] as const).map((side) => {
                    const s = tr.outlook_30_60_90[side];
                    return (
                      <tr key={side}>
                        <td>
                          <strong>{side === "receivables" ? "Receivables" : "Payables"}</strong>
                        </td>
                        <td>{formatInrExact(s.confirmed_overdue.total)}</td>
                        <td>{formatInrExact(s.due_today.total)}</td>
                        <td>{formatInrExact(s.non_overlapping_future_bands["1_30"].total)}</td>
                        <td>{formatInrExact(s.non_overlapping_future_bands["31_60"].total)}</td>
                        <td>{formatInrExact(s.non_overlapping_future_bands["61_90"].total)}</td>
                        <td>{formatInrExact(s.non_overlapping_future_bands["91_plus"].total)}</td>
                        <td>
                          {formatInrExact(s.due_date_unknown.total)} ({s.due_date_unknown.count})
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="caption">{wc.disclosure}</p>
          </section>
        </>
      )}
    </div>
  );
}
