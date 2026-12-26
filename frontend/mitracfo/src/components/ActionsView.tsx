/**
 * CFO-17 Early-Warning Signals & CFO-18 Action Management View.
 * Enforces separate recommendation/task/outcome states, Due Date Unknown separation,
 * and human-only independent verification (CR-18-04).
 */

import { useCallback, useEffect, useState } from "react";
import {
  acknowledgeWarning,
  decideActionRecommendation,
  fetchActions,
  fetchWarnings,
  syncWarningsAndActions,
  transitionActionTask,
} from "../lib/apiClient";
import type { CfoActionsSummary, CfoManagementAction, CfoWarningSignal } from "../types";

function sevBadgeClass(sev: string): string {
  if (sev === "critical" || sev === "high") return "badge badge--high";
  if (sev === "medium") return "badge badge--medium";
  return "badge badge--low";
}

export function ActionsView({
  token,
  workspaceId,
  activeUploadId,
  currentUserId,
  canEdit,
}: {
  token: string;
  workspaceId: string;
  activeUploadId: string | null;
  currentUserId: string;
  canEdit: boolean;
}) {
  const [warnings, setWarnings] = useState<CfoWarningSignal[]>([]);
  const [actions, setActions] = useState<CfoManagementAction[]>([]);
  const [summary, setSummary] = useState<CfoActionsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [wRes, aRes] = await Promise.all([
        fetchWarnings(token, workspaceId),
        fetchActions(token, workspaceId),
      ]);
      setWarnings(wRes.warnings);
      setActions(aRes.actions);
      setSummary(aRes.summary);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load warnings and actions.");
    } finally {
      setLoading(false);
    }
  }, [token, workspaceId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSync() {
    if (!activeUploadId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await syncWarningsAndActions(token, workspaceId, activeUploadId);
      setNotice(
        `Synced snapshot: ${res.warnings_created} new warning(s) (${res.warnings_total_in_snapshot} in snapshot) and ` +
          `${res.actions_created} new action(s) (${res.actions_total_in_snapshot} in snapshot).`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sync failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAck(warningId: string) {
    setBusy(true);
    setError(null);
    try {
      await acknowledgeWarning(token, workspaceId, warningId);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to acknowledge warning.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDecision(actionId: string, state: CfoManagementAction["recommendation_state"]) {
    setBusy(true);
    setError(null);
    try {
      await decideActionRecommendation(token, workspaceId, actionId, state, `Marked ${state} via workspace UI.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision update failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleTransition(
    actionId: string,
    state: CfoManagementAction["task_state"],
    extra?: { owner_user_id?: string },
  ) {
    setBusy(true);
    setError(null);
    try {
      await transitionActionTask(token, workspaceId, actionId, state, `Transitioned to ${state} via workspace UI.`, extra);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Task transition blocked.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div className="toolbar">
        <div>
          <h2 className="page-title">Warnings &amp; Actions</h2>
          <p className="page-sub">
            CFO-17 early-warning episodes &amp; CFO-18 accountable actions with independent closure controls
          </p>
        </div>
        {canEdit && activeUploadId && (
          <button type="button" className="btn btn--primary" disabled={busy} onClick={handleSync}>
            Sync from Active Snapshot
          </button>
        )}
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

      {summary && (
        <section className="kpi-grid" aria-label="Action summary">
          <div className="kpi-card">
            <span className="kpi-label">Open Actions</span>
            <span className="kpi-value">{summary.open}</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Overdue</span>
            <span className="kpi-value">{summary.overdue}</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Due Date Unknown</span>
            <span className="kpi-value">{summary.due_date_unknown_open}</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Awaiting Decision</span>
            <span className="kpi-value">{summary.awaiting_decision}</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Independently Verified</span>
            <span className="kpi-value">{summary.independently_verified}</span>
          </div>
        </section>
      )}

      <section className="card">
        <h3>Early-Warning Signals (CFO-17)</h3>
        {loading ? (
          <p className="card-sub">Loading warning signals...</p>
        ) : warnings.length === 0 ? (
          <p className="card-sub">No persisted warning signals yet. Sync from an accepted snapshot to populate episodes.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Severity</th>
                  <th>Signal</th>
                  <th>Readiness</th>
                  <th>Status</th>
                  <th>Observed / Rule</th>
                  <th>As Of</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {warnings.map((w) => (
                  <tr key={w.id}>
                    <td>
                      <span className={sevBadgeClass(w.severity)}>{w.severity}</span>
                    </td>
                    <td>
                      <strong>{w.signal_code}</strong>
                      <div className="caption">{w.rationale}</div>
                    </td>
                    <td>{w.readiness_state}</td>
                    <td>{w.status}</td>
                    <td>
                      <div>{w.observed_value}</div>
                      <div className="caption">{w.threshold_rule}</div>
                    </td>
                    <td>{w.as_of_date}</td>
                    <td>
                      {canEdit && w.status === "detected" ? (
                        <button type="button" className="btn btn--secondary" disabled={busy} onClick={() => handleAck(w.id)}>
                          Acknowledge
                        </button>
                      ) : (
                        <span className="caption">{w.acknowledged_at ? "Acknowledged" : "—"}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h3>Management Actions (CFO-18)</h3>
        {loading ? (
          <p className="card-sub">Loading management actions...</p>
        ) : actions.length === 0 ? (
          <p className="card-sub">No persisted actions yet. Sync from an accepted snapshot to begin tracking.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Priority</th>
                  <th>Action</th>
                  <th>Decision</th>
                  <th>Task State</th>
                  <th>Outcome</th>
                  <th>Due Date</th>
                  <th>Controls</th>
                </tr>
              </thead>
              <tbody>
                {actions.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <span className={sevBadgeClass(a.priority)}>{a.priority}</span>
                    </td>
                    <td>
                      <strong>{a.title}</strong>
                      <div className="caption">{a.description}</div>
                    </td>
                    <td>{a.recommendation_state}</td>
                    <td>
                      {a.task_state}
                      {a.is_overdue && <div className="caption">Overdue</div>}
                    </td>
                    <td>{a.outcome_state}</td>
                    <td>{a.current_due_date ?? "Due Date Unknown"}</td>
                    <td>
                      {canEdit ? (
                        <div className="btn-row">
                          {a.recommendation_state === "awaiting_decision" && (
                            <>
                              <button
                                type="button"
                                className="btn btn--secondary"
                                disabled={busy}
                                onClick={() => handleDecision(a.id, "approved")}
                              >
                                Approve
                              </button>
                              <button
                                type="button"
                                className="btn btn--secondary"
                                disabled={busy}
                                onClick={() => handleDecision(a.id, "deferred")}
                              >
                                Defer
                              </button>
                            </>
                          )}
                          {a.task_state === "awaiting_acceptance" && a.recommendation_state !== "rejected" && (
                            <button
                              type="button"
                              className="btn btn--secondary"
                              disabled={busy}
                              onClick={() => handleTransition(a.id, "active", { owner_user_id: currentUserId })}
                            >
                              Accept &amp; Start
                            </button>
                          )}
                          {a.task_state === "active" && (
                            <button
                              type="button"
                              className="btn btn--secondary"
                              disabled={busy}
                              onClick={() => handleTransition(a.id, "completion_claimed")}
                            >
                              Claim Complete
                            </button>
                          )}
                          {a.task_state === "completion_claimed" && (
                            <button
                              type="button"
                              className="btn btn--secondary"
                              disabled={busy}
                              onClick={() => handleTransition(a.id, "independently_verified")}
                            >
                              Verify
                            </button>
                          )}
                          {a.task_state === "independently_verified" && (
                            <button
                              type="button"
                              className="btn btn--secondary"
                              disabled={busy}
                              onClick={() => handleTransition(a.id, "closed")}
                            >
                              Close
                            </button>
                          )}
                        </div>
                      ) : (
                        <span className="caption">Read-only</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
