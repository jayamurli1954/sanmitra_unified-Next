/**
 * Accessible inline SVG financial charts with data-table alternatives (FE-02).
 * Uses bounded visual coordinates only; all labels show exact backend Decimal strings.
 */

import { formatInrExact, formatPctExact, toChartCoord } from "../lib/format";
import type { LiquidityHorizon, SideIntelligence, TreasuryWeekRow } from "../types";

export function AgingBarChart({ side, title }: { side: SideIntelligence; title: string }) {
  const buckets = [
    side.aging_buckets["1_30"],
    side.aging_buckets["31_60"],
    side.aging_buckets["61_90"],
    side.aging_buckets["91_plus"],
  ];
  const maxVal = Math.max(...buckets.map((b) => toChartCoord(b.total)), 1);
  const colors = ["#438c7a", "#8a6116", "#b66828", "#a03e35"];

  return (
    <div className="card">
      <h3 className="card-title">{title}</h3>
      <p className="card-sub">Confirmed overdue items only (Due Date Unknown excluded)</p>
      <svg
        className="chart-svg"
        viewBox="0 0 460 156"
        role="img"
        aria-labelledby={`aging-${title.replace(/\s+/g, "-")}`}
      >
        <title id={`aging-${title.replace(/\s+/g, "-")}`}>{title} in INR</title>
        <desc>Horizontal bars comparing confirmed overdue aging buckets 1-30, 31-60, 61-90, and 91+ days.</desc>
        {buckets.map((b, idx) => {
          const y = 12 + idx * 35;
          const w = Math.max(toChartCoord(b.total) > 0 ? 4 : 0, Math.round((toChartCoord(b.total) / maxVal) * 230));
          return (
            <g key={b.label}>
              <text x="4" y={y + 16} className="svg-label">
                {b.label}
              </text>
              <rect x="92" y={y + 2} width="230" height="20" rx="4" fill="#eef3f2" />
              <rect x="92" y={y + 2} width={w} height="20" rx="4" fill={colors[idx]} />
              <text x="330" y={y + 16} className="svg-value">
                {formatInrExact(b.total)}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="table-wrap">
        <table className="fin-table">
          <thead>
            <tr>
              <th>Bucket</th>
              <th className="num">Items</th>
              <th className="num">Amount (INR)</th>
            </tr>
          </thead>
          <tbody>
            {buckets.map((b) => (
              <tr key={b.label}>
                <td>{b.label}</td>
                <td className="num">{b.count}</td>
                <td className="num">{formatInrExact(b.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function ConcentrationBarChart({ side, title }: { side: SideIntelligence; title: string }) {
  const parties = side.concentration.top_parties;
  const maxVal = Math.max(...parties.map((p) => toChartCoord(p.amount)), 1);

  return (
    <div className="card">
      <h3 className="card-title">{title}</h3>
      <p className="card-sub">
        Top-1: {formatPctExact(side.concentration.top_1_share_pct)} &middot; Top-3:{" "}
        {formatPctExact(side.concentration.top_3_share_pct)} &middot; Top-5:{" "}
        {formatPctExact(side.concentration.top_5_share_pct)}
      </p>
      {parties.length === 0 ? (
        <p className="empty-inline">No outstanding parties in this snapshot.</p>
      ) : (
        <>
          <svg
            className="chart-svg"
            viewBox={`0 0 460 ${Math.max(48, parties.length * 32 + 12)}`}
            role="img"
            aria-label={`${title} bar chart`}
          >
            <title>{title}</title>
            {parties.map((p, idx) => {
              const y = 8 + idx * 32;
              const w = Math.max(4, Math.round((toChartCoord(p.amount) / maxVal) * 190));
              const shortName = p.party.length > 18 ? `${p.party.slice(0, 17)}\u2026` : p.party;
              return (
                <g key={`${p.party}-${idx}`}>
                  <text x="4" y={y + 15} className="svg-label">
                    {shortName}
                  </text>
                  <rect x="135" y={y + 2} width="190" height="18" rx="4" fill="#eef3f2" />
                  <rect x="135" y={y + 2} width={w} height="18" rx="4" fill="#173247" />
                  <text x="332" y={y + 15} className="svg-value">
                    {formatPctExact(p.share_pct)}
                  </text>
                </g>
              );
            })}
          </svg>
          <div className="table-wrap">
            <table className="fin-table">
              <thead>
                <tr>
                  <th>Party</th>
                  <th className="num">Amount (INR)</th>
                  <th className="num">Share</th>
                </tr>
              </thead>
              <tbody>
                {parties.map((p, idx) => (
                  <tr key={`${p.party}-${idx}`}>
                    <td>{p.party}</td>
                    <td className="num">{formatInrExact(p.amount)}</td>
                    <td className="num">{formatPctExact(p.share_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <p className="caption">{side.concentration.disclosure}</p>
    </div>
  );
}

export function LiquidityHorizonChart({
  cashStr,
  horizons,
}: {
  cashStr: string;
  horizons: Record<"7d" | "14d" | "30d", LiquidityHorizon>;
}) {
  const list = [horizons["7d"], horizons["14d"], horizons["30d"]];
  const cashVal = toChartCoord(cashStr);
  const maxVal = Math.max(cashVal, ...list.map((h) => toChartCoord(h.identified_obligations)), 1);

  return (
    <div className="card">
      <h3 className="card-title">Identified Obligations by Horizon (Non-Cumulative)</h3>
      <p className="card-sub">
        Each horizon = Confirmed Overdue + Due Today + Strictly Future Payable Obligations (no double counting)
      </p>
      <svg className="chart-svg" viewBox="0 0 460 150" role="img" aria-label="Liquidity obligations by horizon">
        <title>Identified payable obligations compared with reported cash</title>
        <desc>Each bar shows stacked overdue, due today, and strictly future payables for 7, 14, and 30 day horizons.</desc>
        {list.map((h, idx) => {
          const y = 16 + idx * 42;
          const ovW = Math.round((toChartCoord(h.components.overdue_payables) / maxVal) * 240);
          const tdW = Math.round((toChartCoord(h.components.payables_due_today) / maxVal) * 240);
          const ftW = Math.round((toChartCoord(h.components.future_payables_in_horizon) / maxVal) * 240);
          return (
            <g key={h.horizon_days}>
              <text x="4" y={y + 17} className="svg-label">
                {h.horizon_days}-day
              </text>
              <rect x="64" y={y + 2} width="240" height="22" rx="4" fill="#eef3f2" />
              <rect x="64" y={y + 2} width={ovW} height="22" fill="#a03e35" />
              <rect x={64 + ovW} y={y + 2} width={tdW} height="22" fill="#8a6116" />
              <rect x={64 + ovW + tdW} y={y + 2} width={ftW} height="22" fill="#438c7a" />
              <text x="312" y={y + 17} className="svg-value">
                {formatInrExact(h.identified_obligations)}
              </text>
            </g>
          );
        })}
        {/* Reported cash reference line */}
        <line
          x1={64 + Math.round((cashVal / maxVal) * 240)}
          x2={64 + Math.round((cashVal / maxVal) * 240)}
          y1="8"
          y2="138"
          stroke="#102b3f"
          strokeWidth="2"
          strokeDasharray="4 3"
        />
      </svg>
      <div className="legend">
        <span><i style={{ background: "#a03e35" }} /> Overdue</span>
        <span><i style={{ background: "#8a6116" }} /> Due Today</span>
        <span><i style={{ background: "#438c7a" }} /> Future in Horizon</span>
        <span><i style={{ background: "#102b3f" }} /> Cash &amp; Bank ({formatInrExact(cashStr)})</span>
      </div>
    </div>
  );
}

export function SnapshotMixChart({
  cash,
  receivables,
  payables,
}: {
  cash: string;
  receivables: string;
  payables: string;
}) {
  const rows = [
    { label: "Cash & Bank", val: cash, color: "#166a53" },
    { label: "Receivables", val: receivables, color: "#2d5680" },
    { label: "Payables", val: payables, color: "#b66828" },
  ];
  const maxVal = Math.max(...rows.map((r) => toChartCoord(r.val)), 1);

  return (
    <div className="card">
      <h3 className="card-title">Snapshot Balance Mix</h3>
      <p className="card-sub">Cash &amp; bank vs. total trade receivables and payables (INR)</p>
      <svg className="chart-svg" viewBox="0 0 460 120" role="img" aria-label="Snapshot balance mix in INR">
        <title>Snapshot Balance Mix in INR</title>
        {rows.map((r, idx) => {
          const y = 12 + idx * 36;
          const w = Math.max(toChartCoord(r.val) > 0 ? 4 : 0, Math.round((toChartCoord(r.val) / maxVal) * 230));
          return (
            <g key={r.label}>
              <text x="4" y={y + 16} className="svg-label">{r.label}</text>
              <rect x="92" y={y + 2} width="230" height="20" rx="4" fill="#eef3f2" />
              <rect x="92" y={y + 2} width={w} height="20" rx="4" fill={r.color} />
              <text x="330" y={y + 16} className="svg-value">{formatInrExact(r.val)}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function TreasuryLadderChart({ weeks }: { weeks: TreasuryWeekRow[] }) {
  const maxAbs = Math.max(...weeks.map((w) => Math.abs(toChartCoord(w.closing_cash))), 1);
  return (
    <div className="card">
      <h3 className="card-title">13-Week Closing Cash Trajectory (CFO-04)</h3>
      <p className="card-sub">Green bars = positive closing balance; amber = below buffer; red = projected shortfall</p>
      <svg className="chart-svg" viewBox="0 0 520 150" role="img" aria-label="13-week closing cash projection">
        <title>13-Week Closing Cash Trajectory</title>
        <line x1="20" y1="88" x2="505" y2="88" stroke="#c8d6d4" strokeWidth="1" />
        {weeks.map((w, idx) => {
          const val = toChartCoord(w.closing_cash);
          const barH = Math.max(val !== 0 ? 4 : 0, Math.round((Math.abs(val) / maxAbs) * 68));
          const x = 24 + idx * 37;
          const y = val >= 0 ? 88 - barH : 88;
          const fill = w.is_negative ? "#9a372f" : w.breaches_buffer ? "#8a6116" : "#2f6e5f";
          return (
            <g key={w.week_number}>
              <rect x={x} y={y} width="24" height={barH} rx="3" fill={fill} />
              <text x={x + 12} y="138" textAnchor="middle" className="svg-label">W{w.week_number}</text>
            </g>
          );
        })}
      </svg>
      <div className="legend">
        <span><i style={{ background: "#2f6e5f" }} /> Positive / Above Buffer</span>
        <span><i style={{ background: "#8a6116" }} /> Below Buffer</span>
        <span><i style={{ background: "#9a372f" }} /> Projected Shortfall</span>
      </div>
    </div>
  );
}
