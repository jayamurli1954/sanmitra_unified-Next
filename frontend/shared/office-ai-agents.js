// ====================================================================
// OfficeMitra AI Agents tab (ADR-018) — shared by the standalone OfficeMitra
// app and the MitraBooks Office AI workspace.
//
// Agents are software-agnostic: they read a standard business snapshot from
// MitraBooks (live) or an Excel export from any accounting software (Tally,
// Busy, Zoho, QuickBooks, ...). v1 agent: Morning Brief.
// API: /api/v1/officemitra/agents*, /api/v1/officemitra/agents-data/*
// ====================================================================

import { downloadApiFile } from "./api-client.js";

export const AGENTS_STATE_DEFAULTS = {
  agentsEnabled: false,
  agentsItems: [],
  agentsSources: [],
  agentsUpload: null,
  agentsLatest: null,
  agentsRuns: [],
  agentsSoftware: "",
};

const AGENT_KEY = "morning_brief";
const COMPLIANCE_LABELS = {
  gst: "GST returns",
  tds: "TDS deposit and returns",
  payroll: "PF / ESI",
  advance_tax: "Advance tax",
};

export function applyAgentsPing(state, payload) {
  state.agentsEnabled = !!payload?.agents_enabled;
}

export function clearAgentsPing(state) {
  state.agentsEnabled = false;
}

function agentItem(state) {
  return (state.agentsItems || []).find((item) => item.key === AGENT_KEY) || null;
}

function fmtDateTime(value) {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
}

export async function refreshAgentsData(state, { apiRequest, unwrap }) {
  const payload = unwrap(await apiRequest("/api/v1/officemitra/agents"));
  state.agentsItems = payload.items || [];
  state.agentsSources = payload.data_sources || [];
  state.agentsUpload = payload.upload || null;
  const latest = unwrap(await apiRequest(`/api/v1/officemitra/agents/${AGENT_KEY}/latest`));
  state.agentsLatest = latest.run || null;
  const runs = unwrap(await apiRequest(`/api/v1/officemitra/agents/${AGENT_KEY}/runs?limit=10`));
  state.agentsRuns = runs.items || [];
}

function renderSourceSection(state, esc, cfg) {
  const options = [["auto", "Automatic (MitraBooks if available, else upload)"]]
    .concat((state.agentsSources || []).map((s) => [s.key, `${s.label}${s.available ? "" : " — not enabled"}`]));
  const select = options
    .map(([key, label]) => `<option value="${esc(key)}" ${cfg.data_source === key ? "selected" : ""}>${esc(label)}</option>`)
    .join("");
  const up = state.agentsUpload;
  const upLine = up
    ? `<p class="muted">Last upload: <strong>${esc(up.filename || "")}</strong> (${esc(up.source_label || "")}) · figures as of ${esc(up.as_of || "")} · ${esc(String(up.receivables))} receivable and ${esc(String(up.payables))} payable bills · uploaded ${esc(fmtDateTime(up.uploaded_at))}</p>`
    : `<p class="muted">No upload yet.</p>`;
  return `
    <fieldset class="stack-form" style="border:1px solid var(--border,#ddd);padding:0.75rem;border-radius:8px;">
      <legend><strong>1. Your books</strong></legend>
      <p class="muted" style="margin:0;">Agents work with any accounting software. Use MitraBooks live, or export bills outstanding from Tally, Busy, Zoho, QuickBooks (or Excel) and upload them here.</p>
      <label>Data source
        <select data-agents-field="data_source">${select}</select>
      </label>
      <div style="display:flex;gap:0.5rem;flex-wrap:wrap;align-items:end;">
        <label>Exported from (optional)
          <input type="text" placeholder="e.g. Tally Prime" maxlength="40" data-agents-field="software" value="${esc(state.agentsSoftware || "")}" />
        </label>
        <input type="file" accept=".xlsx" data-agents-field="file" />
        <button class="primary" type="button" data-office-ai-action="agents-upload">Upload workbook</button>
        <button class="secondary" type="button" data-office-ai-action="agents-template">Download template</button>
      </div>
      ${upLine}
    </fieldset>`;
}

function renderSettingsSection(esc, cfg) {
  const comp = cfg.options?.compliance || {};
  const compBoxes = Object.entries(COMPLIANCE_LABELS)
    .map(([key, label]) => `<label style="display:inline-flex;gap:0.3rem;align-items:center;margin-right:1rem;">
        <input type="checkbox" data-agents-compliance="${esc(key)}" ${comp[key] ? "checked" : ""} /> ${esc(label)}</label>`)
    .join("");
  return `
    <fieldset class="stack-form" style="border:1px solid var(--border,#ddd);padding:0.75rem;border-radius:8px;">
      <legend><strong>2. Schedule and delivery</strong></legend>
      <label style="display:inline-flex;gap:0.4rem;align-items:center;">
        <input type="checkbox" data-agents-field="enabled" ${cfg.enabled ? "checked" : ""} /> Send the Morning Brief every day
      </label>
      <label>Send at (India time)
        <input type="time" data-agents-field="send_time" value="${esc(cfg.send_time || "08:00")}" />
      </label>
      <label style="display:inline-flex;gap:0.4rem;align-items:center;">
        <input type="checkbox" data-agents-channel="email" ${cfg.channels?.email ? "checked" : ""} /> Email
      </label>
      <label>Email recipients (comma separated)
        <input type="text" data-agents-field="email_recipients" value="${esc((cfg.email_recipients || []).join(", "))}" />
      </label>
      <label style="display:inline-flex;gap:0.4rem;align-items:center;">
        <input type="checkbox" data-agents-channel="whatsapp" ${cfg.channels?.whatsapp ? "checked" : ""} /> WhatsApp (one-tap send link)
      </label>
      <label>WhatsApp numbers (comma separated)
        <input type="text" placeholder="98450 12345" data-agents-field="whatsapp_numbers" value="${esc((cfg.whatsapp_numbers || []).join(", "))}" />
      </label>
      <label>Look ahead (days)
        <input type="number" min="1" max="31" data-agents-field="lookahead_days" value="${esc(String(cfg.options?.lookahead_days || 7))}" />
      </label>
      <div><span class="muted">Deadlines to include:</span><br/>${compBoxes}</div>
      <div><button class="primary" type="button" data-office-ai-action="agents-save">Save settings</button></div>
    </fieldset>`;
}

function renderLatestSection(state, esc) {
  const run = state.agentsLatest;
  const actions = `
    <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
      <button class="primary" type="button" data-office-ai-action="agents-run">Preview today's brief</button>
      <button class="secondary" type="button" data-office-ai-action="agents-run-send">Run and send now</button>
    </div>`;
  if (!run?.output) {
    return `<div class="stack-form"><h4 style="margin:0;">3. Today's brief</h4>${actions}<p class="muted">No brief yet. Upload your books (or use MitraBooks) and click Preview.</p></div>`;
  }
  const out = run.output;
  const waLinks = (run.deliveries || []).filter((d) => d.channel === "whatsapp" && d.link);
  const waButtons = waLinks.length
    ? waLinks.map((d) => `<a class="secondary button-link" href="${esc(d.link)}" target="_blank" rel="noopener">Send on WhatsApp to ${esc(d.to)}</a>`).join(" ")
    : (out.share_link ? `<a class="secondary button-link" href="${esc(out.share_link)}" target="_blank" rel="noopener">Share on WhatsApp</a>` : "");
  return `
    <div class="stack-form">
      <h4 style="margin:0;">3. Today's brief</h4>
      ${actions}
      <p class="muted">Generated ${esc(fmtDateTime(run.finished_at))}${run.trigger ? ` (${esc(run.trigger)})` : ""} · source: ${esc(out.brief?.source_label || "")} · ${waButtons}</p>
      <iframe title="Morning Brief" sandbox="" style="width:100%;min-height:640px;border:1px solid var(--border,#ddd);border-radius:8px;background:#fff;" srcdoc="${esc(out.html || "")}"></iframe>
    </div>`;
}

function renderRunsSection(state, esc) {
  const rows = (state.agentsRuns || []).map((r) => {
    const sent = (r.deliveries || []).map((d) => `${d.channel}${d.to ? " " + d.to : ""}: ${d.ok ? d.detail : "failed (" + d.detail + ")"}`).join("; ");
    return `<tr><td>${esc(fmtDateTime(r.started_at))}</td><td>${esc(r.trigger || "")}</td><td>${esc(r.status || "")}</td><td>${esc(r.error || sent)}</td></tr>`;
  }).join("");
  return `
    <details>
      <summary>Run history</summary>
      <table class="data-table"><thead><tr><th>Started</th><th>Trigger</th><th>Status</th><th>Detail</th></tr></thead>
      <tbody>${rows || `<tr><td colspan="4" class="muted">No runs yet.</td></tr>`}</tbody></table>
    </details>`;
}

export function renderAgentsPanel(state, esc) {
  const item = agentItem(state);
  if (!item) return `<p class="muted">Loading agents…</p>`;
  const cfg = item.config || {};
  return `
    <div class="stack-form">
      <div>
        <h4 style="margin:0;">${esc(item.name)}</h4>
        <p class="muted" style="margin:0.25rem 0 0;">${esc(item.description)}</p>
        <p class="muted" style="margin:0.25rem 0 0;">Figures come straight from your books; the AI only adds a short note and never changes a number. Statutory dates are standard due dates — check for extensions.</p>
      </div>
      ${renderSourceSection(state, esc, cfg)}
      ${renderSettingsSection(esc, cfg)}
      ${renderLatestSection(state, esc)}
      ${renderRunsSection(state, esc)}
    </div>`;
}

export function syncAgentsFields(root, state) {
  const software = root?.querySelector("[data-agents-field='software']");
  if (software) state.agentsSoftware = software.value || "";
}

function readConfigForm(root) {
  const q = (sel) => root.querySelector(sel);
  const list = (value) => String(value || "").split(/[,;\n]/).map((s) => s.trim()).filter(Boolean);
  const compliance = {};
  root.querySelectorAll("[data-agents-compliance]").forEach((box) => {
    compliance[box.getAttribute("data-agents-compliance")] = !!box.checked;
  });
  return {
    enabled: !!q("[data-agents-field='enabled']")?.checked,
    send_time: q("[data-agents-field='send_time']")?.value || "08:00",
    data_source: q("[data-agents-field='data_source']")?.value || "auto",
    channels: {
      email: !!q("[data-agents-channel='email']")?.checked,
      whatsapp: !!q("[data-agents-channel='whatsapp']")?.checked,
    },
    email_recipients: list(q("[data-agents-field='email_recipients']")?.value),
    whatsapp_numbers: list(q("[data-agents-field='whatsapp_numbers']")?.value),
    options: {
      lookahead_days: Number(q("[data-agents-field='lookahead_days']")?.value || 7),
      compliance,
    },
  };
}

function runNotice(run) {
  if (!run) return "";
  if (run.status !== "succeeded") return `Brief could not be generated: ${run.error || "unknown error"}`;
  const failed = (run.deliveries || []).filter((d) => !d.ok);
  const emailed = (run.deliveries || []).filter((d) => d.channel === "email" && d.ok).length;
  let msg = "Brief ready.";
  if (emailed) msg += ` Emailed to ${emailed} recipient(s).`;
  if (failed.length) msg += ` ${failed.length} delivery problem(s): ${failed.map((d) => `${d.channel} ${d.to || ""} ${d.detail}`).join("; ")}.`;
  return msg;
}

/** Returns true when the action belonged to this tab. */
export async function handleAgentsAction(action, el, ctx) {
  if (!String(action || "").startsWith("agents-")) return false;
  const { state, apiRequest, unwrap, resolveAppKey, formatApiDetail } = ctx;
  const root = el?.closest?.("[data-office-ai-root]");

  if (action === "agents-save") {
    if (!root) throw new Error("Settings form not found");
    unwrap(await apiRequest(`/api/v1/officemitra/agents/${AGENT_KEY}/config`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readConfigForm(root)),
    }));
    state.notice = "Agent settings saved.";
  } else if (action === "agents-upload") {
    const file = root?.querySelector("[data-agents-field='file']")?.files?.[0];
    if (!file) throw new Error("Choose the .xlsx workbook to upload");
    const formData = new FormData();
    formData.append("file", file);
    formData.append("software", state.agentsSoftware || "");
    const result = unwrap(await apiRequest("/api/v1/officemitra/agents-data/upload", { method: "POST", body: formData }));
    const up = result.upload || {};
    state.notice = `Uploaded: ${up.receivables ?? 0} receivable and ${up.payables ?? 0} payable bills, figures as of ${up.as_of || "—"}.`;
  } else if (action === "agents-template") {
    const result = await downloadApiFile(resolveAppKey(), "/api/v1/officemitra/agents-data/template",
      "officemitra-books-summary-template.xlsx", { timeoutMs: 30000 });
    if (!result?.ok) throw new Error(formatApiDetail(result?.payload?.detail) || "Template download failed");
    state.notice = "Template downloaded.";
  } else if (action === "agents-run" || action === "agents-run-send") {
    const deliver = action === "agents-run-send";
    const result = unwrap(await apiRequest(`/api/v1/officemitra/agents/${AGENT_KEY}/run?deliver=${deliver}`, {
      method: "POST",
      timeoutMs: 90000,
    }));
    state.notice = runNotice(result.run);
  } else {
    return false;
  }
  await refreshAgentsData(state, { apiRequest, unwrap });
  return true;
}
