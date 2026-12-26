/**
 * CFO-12 Statutory Compliance Oversight view.
 * Zero invented statutory deadlines or tax amounts; unknown due dates stay separated.
 */

import { useCallback, useEffect, useState } from "react";
import {
  createComplianceObligation,
  fetchComplianceObligations,
  updateComplianceObligation,
} from "../lib/apiClient";
import { formatInrExact } from "../lib/format";
import type { ComplianceCategory, ComplianceListResponse, ComplianceStatus } from "../types";

export function ComplianceView({
  token,
  workspaceId,
  canEdit,
}: {
  token: string;
  workspaceId: string;
  canEdit: boolean;
}) {
  const [data, setData] = useState<ComplianceListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [category, setCategory] = useState<ComplianceCategory>("gst");
  const [title, setTitle] = useState("");
  const [period, setPeriod] = useState("");
  const [formRef, setFormRef] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [exposure, setExposure] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchComplianceObligations(token, workspaceId);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load compliance obligations.");
    } finally {
      setLoading(false);
    }
  }, [token, workspaceId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleAdd() {
    if (!title.trim() || !period.trim()) {
      setError("Title and period label are required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await createComplianceObligation(token, workspaceId, {
        category,
        title: title.trim(),
        period_label: period.trim(),
        authority_or_form: formRef.trim() || undefined,
        due_date: dueDate.trim() || undefined,
        estimated_exposure_amount: exposure.trim() || undefined,
      });
      setTitle("");
      setPeriod("");
      setFormRef("");
      setDueDate("");
      setExposure("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to add obligation.");
    } finally {
      setBusy(false);
    }
  }

  async function handleStatus(id: string, status: ComplianceStatus) {
    setBusy(true);
    setError(null);
    try {
      await updateComplianceObligation(token, workspaceId, id, { status });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div>
        <h2 className="page-title">Statutory Compliance</h2>
        <p className="page-sub">
          CFO-12 evidence-based obligation tracker (CA/CS/legal verification required)
        </p>
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          {error}
        </div>
      )}

      {data && (
        <section className="kpi-grid">
          <div className="kpi-card">
            <span className="kpi-label">Open Obligations</span>
            <span className="kpi-value">{data.summary.open}</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Confirmed Overdue</span>
            <span className="kpi-value">{data.summary.confirmed_overdue}</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Due Date Unknown</span>
            <span className="kpi-value">{data.summary.due_date_unknown_open}</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Due in 7d / 30d</span>
            <span className="kpi-value">
              {data.summary.due_within_7d} / {data.summary.due_within_30d}
            </span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Open Exposure</span>
            <span className="kpi-value">{formatInrExact(data.summary.open_estimated_exposure)}</span>
          </div>
        </section>
      )}

      {canEdit && (
        <section className="card">
          <h3>Add Compliance Obligation</h3>
          <div className="kpi-grid">
            <label className="field">
              <span>Category</span>
              <select value={category} onChange={(e) => setCategory(e.target.value as ComplianceCategory)}>
                <option value="gst">GST</option>
                <option value="tds_tcs">TDS / TCS</option>
                <option value="income_tax">Income Tax</option>
                <option value="payroll_labour">Payroll / Labour</option>
                <option value="corporate_mca">Corporate / MCA</option>
                <option value="msme">MSME</option>
                <option value="fema">FEMA</option>
                <option value="customs">Customs</option>
                <option value="other">Other</option>
              </select>
            </label>
            <label className="field">
              <span>Title</span>
              <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g., Monthly Return" />
            </label>
            <label className="field">
              <span>Period</span>
              <input type="text" value={period} onChange={(e) => setPeriod(e.target.value)} placeholder="e.g., Nov 2026" />
            </label>
            <label className="field">
              <span>Form (Opt.)</span>
              <input type="text" value={formRef} onChange={(e) => setFormRef(e.target.value)} placeholder="e.g., GSTR-3B" />
            </label>
            <label className="field">
              <span>Due Date (Opt.)</span>
              <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
            </label>
            <label className="field">
              <span>Est. Exposure (INR)</span>
              <input type="text" value={exposure} onChange={(e) => setExposure(e.target.value)} placeholder="Optional" />
            </label>
          </div>
          <div className="btn-row">
            <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void handleAdd()}>
              Add Obligation
            </button>
          </div>
        </section>
      )}

      <section className="card">
        <h3>Obligations Register</h3>
        {loading ? (
          <p className="card-sub">Loading obligations...</p>
        ) : !data || data.obligations.length === 0 ? (
          <p className="card-sub">No compliance obligations recorded yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Category</th>
                  <th>Title / Form</th>
                  <th>Period</th>
                  <th>Due Date</th>
                  <th>Status</th>
                  <th>Exposure</th>
                  <th>Controls</th>
                </tr>
              </thead>
              <tbody>
                {data.obligations.map((o) => (
                  <tr key={o.id}>
                    <td>{o.category.toUpperCase()}</td>
                    <td>
                      <strong>{o.title}</strong>
                      {o.authority_or_form && <div className="caption">{o.authority_or_form}</div>}
                    </td>
                    <td>{o.period_label}</td>
                    <td>
                      {o.due_date ?? "Due Date Unknown"}
                      {o.is_overdue && <div className="caption">Overdue</div>}
                    </td>
                    <td>{o.status}</td>
                    <td>{o.estimated_exposure_amount ? formatInrExact(o.estimated_exposure_amount) : "—"}</td>
                    <td>
                      {canEdit && o.status !== "filed_verified" ? (
                        <div className="btn-row">
                          {o.status === "open" && (
                            <button
                              type="button"
                              className="btn btn--secondary"
                              disabled={busy}
                              onClick={() => void handleStatus(o.id, "pending_ca_review")}
                            >
                              Send to CA Review
                            </button>
                          )}
                          <button
                            type="button"
                            className="btn btn--secondary"
                            disabled={busy}
                            onClick={() => void handleStatus(o.id, "filed_verified")}
                          >
                            Mark Filed &amp; Verified
                          </button>
                        </div>
                      ) : (
                        <span className="caption">{o.verified_at ? "Verified" : "Read-only"}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && <p className="caption">{data.disclosure}</p>}
      </section>
    </div>
  );
}
