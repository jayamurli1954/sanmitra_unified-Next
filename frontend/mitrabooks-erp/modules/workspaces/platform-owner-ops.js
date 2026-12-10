// ====================================================================
// SECTION: PLATFORM OWNER — onboarding + entitlements + workspace switch
// Extracted from app.js per docs/operations/LARGE_FILE_MODULARIZATION_PLAN.md.
// Pure move: logic unchanged. Shell deps injected via initPlatformOwnerOps(...).
// ====================================================================

import {
  getTenantDirectoryState,
  setTenantDirectoryState,
  renderTenantDirectoryResults,
} from "./dashboard-preview-shell.js";

/** @type {Record<string, any> | null} */
let deps = null;

/** DOM refs bound once during init. */
let apiOutput;
let dashboardPreview;
let entitlementDialog;
let entitlementTenantId;
let entitlementTenantLabel;
let entitlementOrgType;
let entitlementAppKey;
let entitlementPlan;
let entitlementStatus;
let entitlementModules;

export function initPlatformOwnerOps(injected) {
  deps = injected;
  apiOutput = injected.apiOutput;
  dashboardPreview = injected.dashboardPreview;
  entitlementDialog = injected.entitlementDialog;
  entitlementTenantId = injected.entitlementTenantId;
  entitlementTenantLabel = injected.entitlementTenantLabel;
  entitlementOrgType = document.getElementById("entitlement-org-type");
  entitlementAppKey = document.getElementById("entitlement-app-key");
  entitlementPlan = injected.entitlementPlan;
  entitlementStatus = injected.entitlementStatus;
  entitlementModules = injected.entitlementModules;
  if (entitlementOrgType && !entitlementOrgType.dataset.bound) {
    entitlementOrgType.dataset.bound = "1";
    entitlementOrgType.addEventListener("change", () => {
      const org = String(entitlementOrgType.value || "").toUpperCase();
      if (entitlementAppKey) {
        const defaults = {
          TEMPLE: "mandirmitra",
          HOUSING: "gruhamitra",
          LEGAL: "legalmitra",
          BUSINESS: "mitrabooks",
          PROFESSIONAL: "mitrabooks",
        };
        entitlementAppKey.value = defaults[org] || "mitrabooks";
      }
      renderEntitlementModules(org, new Set());
    });
  }
  bindComplimentaryPlanHandlers();
  bindTenantDirectoryHandlers();
  bindOnboardingReviewHandlers();
}

// ── Onboarding queue: payment / document review + visible results ──
let onboardingReviewHandlersBound = false;

function apiErrorText(result) {
  const detail = result?.payload?.detail || result?.error || "Request failed";
  return typeof detail === "string" ? detail : JSON.stringify(detail);
}

function showOnboardingResult(html, tone = "ok") {
  dashboardPreview.querySelector("#platform-onboarding-result")?.remove();
  dashboardPreview.insertAdjacentHTML(
    "afterbegin",
    `<div id="platform-onboarding-result" class="module-state ${tone === "ok" ? "ok" : "warn"}" style="white-space:normal">${html}</div>`
  );
}

export async function markOnboardingPayment(requestId, paymentStatus) {
  if (!requestId) return;
  let body;
  if (paymentStatus === "not_required") {
    const reason = String(window.prompt(`Waive payment for ${requestId}? Enter a reason (e.g. complimentary / pilot):`) || "").trim();
    if (reason.length < 3) return;
    body = { payment_status: "not_required", notes: reason };
  } else {
    const reference = window.prompt(`Payment received for ${requestId}.\nTransaction / UTR / receipt reference (optional):`);
    if (reference === null) return;
    const amountText = String(window.prompt("Amount received in INR (optional):") ?? "").trim();
    const amount = amountText ? Number(amountText) : null;
    if (amountText && !(amount >= 0)) {
      showOnboardingResult(`<strong>Amount must be a number.</strong>`, "warn");
      return;
    }
    body = {
      payment_status: "received",
      razorpay_payment_id: String(reference || "").trim() || null,
      amount,
      notes: "Recorded by platform owner",
    };
  }
  const result = await apiRequest(getAppKey(), `/api/v1/onboarding-requests/${encodeURIComponent(requestId)}/payment`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
  renderJson(apiOutput, { onboarding_payment: result });
  await loadPlatformOwnerDashboard();
  showOnboardingResult(
    result.ok
      ? `Payment for <strong>${escapeHtml(requestId)}</strong> marked <strong>${escapeHtml(paymentStatus === "not_required" ? "waived" : "received")}</strong>.`
      : `<strong>Could not update payment:</strong> ${escapeHtml(apiErrorText(result))}`,
    result.ok ? "ok" : "warn"
  );
}

export async function markOnboardingDocumentsVerified(requestId) {
  if (!requestId) return;
  const notes = window.prompt(
    `Confirm you have checked ${requestId}'s documents (registration certificate, authority letter, ID).\nVerification notes:`
  );
  if (notes === null) return;
  // The PATCH replaces the stored document list, so resend what the request already holds.
  const current = await apiRequest(getAppKey(), `/api/v1/onboarding-requests/${encodeURIComponent(requestId)}`, { method: "GET" });
  if (!current.ok) {
    showOnboardingResult(`<strong>Could not load the request:</strong> ${escapeHtml(apiErrorText(current))}`, "warn");
    return;
  }
  const documents = Array.isArray(current.payload?.verification_documents) ? current.payload.verification_documents : [];
  const result = await apiRequest(getAppKey(), `/api/v1/onboarding-requests/${encodeURIComponent(requestId)}/verification`, {
    method: "PATCH",
    body: JSON.stringify({
      document_verification_status: "verified",
      verification_notes: String(notes || "").trim() || null,
      verification_documents: documents,
    }),
  });
  renderJson(apiOutput, { onboarding_verification: result });
  await loadPlatformOwnerDashboard();
  showOnboardingResult(
    result.ok
      ? `Documents for <strong>${escapeHtml(requestId)}</strong> marked <strong>verified</strong>.`
      : `<strong>Could not update verification:</strong> ${escapeHtml(apiErrorText(result))}`,
    result.ok ? "ok" : "warn"
  );
}

function bindOnboardingReviewHandlers() {
  if (onboardingReviewHandlersBound) return;
  onboardingReviewHandlersBound = true;
  document.addEventListener("click", (event) => {
    const button = event.target instanceof Element ? event.target.closest("[data-onboarding-action]") : null;
    if (!button || button.disabled) return;
    const requestId = button.getAttribute("data-request-id") || "";
    const action = button.getAttribute("data-onboarding-action");
    if (action === "payment-received") {
      markOnboardingPayment(requestId, "received");
    } else if (action === "payment-waived") {
      markOnboardingPayment(requestId, "not_required");
    } else if (action === "documents-verified") {
      markOnboardingDocumentsVerified(requestId);
    }
  });
}

// ── Tenant directory (Tenant Status page) — delegated, the page is re-rendered often ──
let tenantDirectoryHandlersBound = false;

function paintTenantDirectory() {
  const box = document.getElementById("platform-tenant-directory-results");
  if (box) box.innerHTML = renderTenantDirectoryResults(getTenantDirectoryState());
}

export async function loadTenantDirectory(filters) {
  const next = { ...getTenantDirectoryState().filters, ...(filters || {}) };
  setTenantDirectoryState({ filters: next, loading: true, error: "" });
  paintTenantDirectory();
  const params = new URLSearchParams();
  if (next.app_key) params.set("app_key", next.app_key);
  if (next.status) params.set("status", next.status);
  if (next.q) params.set("q", next.q);
  const query = params.toString();
  const result = await apiRequest(getAppKey(), `/api/v1/platform-owner/tenants${query ? `?${query}` : ""}`, { method: "GET" });
  if (result.ok) {
    setTenantDirectoryState({ loading: false, error: "", result: result.payload });
  } else {
    const detail = result.payload?.detail || result.error || "Request failed";
    setTenantDirectoryState({ loading: false, error: typeof detail === "string" ? detail : JSON.stringify(detail), result: null });
  }
  paintTenantDirectory();
}

function bindTenantDirectoryHandlers() {
  if (tenantDirectoryHandlersBound) return;
  tenantDirectoryHandlersBound = true;

  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.id !== "platform-tenant-filter") return;
    event.preventDefault();
    const data = new FormData(form);
    loadTenantDirectory({
      app_key: String(data.get("app_key") || ""),
      status: String(data.get("status") || ""),
      q: String(data.get("q") || "").trim(),
    });
  });

  document.addEventListener("click", (event) => {
    const button = event.target instanceof Element ? event.target.closest("[data-tenant-directory-app]") : null;
    if (!button) return;
    setTenantDirectoryState({
      filters: { app_key: button.getAttribute("data-tenant-directory-app") || "", status: "", q: "" },
      result: null,
    });
    setPlatformWorkspace("tenants");
  });
}

// ── Complimentary plans (delegated: the panel is re-rendered on every refresh) ──
let complimentaryHandlersBound = false;

function showComplimentaryResult(html) {
  const box = document.getElementById("complimentary-plan-result");
  if (box) box.innerHTML = html;
}

function bindComplimentaryPlanHandlers() {
  if (complimentaryHandlersBound) return;
  complimentaryHandlersBound = true;

  document.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.id !== "complimentary-plan-form") return;
    event.preventDefault();
    const data = new FormData(form);
    const body = {
      email: String(data.get("email") || "").trim(),
      full_name: String(data.get("full_name") || "").trim() || null,
      organization_name: String(data.get("organization_name") || "").trim() || null,
      app_key: String(data.get("app_key") || "legalmitra"),
      tier: String(data.get("tier") || "pro"),
      days: Number(data.get("days") || 90),
      note: String(data.get("note") || "").trim() || null,
      send_email: data.get("send_email") === "on",
    };
    const submit = form.querySelector('button[type="submit"]');
    if (submit) submit.disabled = true;
    showComplimentaryResult('<p class="muted">Granting access…</p>');
    const result = await apiRequest(getAppKey(), "/api/v1/platform-owner/complimentary-plans", {
      method: "POST",
      body: JSON.stringify(body),
    });
    if (submit) submit.disabled = false;
    if (!result.ok) {
      const detail = result.payload?.detail || result.error || "Request failed";
      showComplimentaryResult(`<p class="pill warn">Could not grant access: ${escapeHtml(typeof detail === "string" ? detail : JSON.stringify(detail))}</p>`);
      return;
    }
    const grant = result.payload || {};
    const until = grant.subscription_expires_at ? new Date(grant.subscription_expires_at).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "";
    const lines = [
      `<strong>${escapeHtml(grant.email)}</strong> now has ${escapeHtml(grant.tier)} on ${escapeHtml(grant.app_key)} until ${escapeHtml(until)}.`,
    ];
    if (grant.account_created) {
      lines.push(`New account created. Login ID: <code>${escapeHtml(grant.email)}</code> · Temporary password: <code>${escapeHtml(grant.temporary_password || "")}</code> (shown once; they must change it at first login).`);
    }
    lines.push(grant.email_sent
      ? "Login details were emailed."
      : `Email not sent${grant.email_error ? ` (${escapeHtml(grant.email_error)})` : ""} — share the details yourself.`);
    form.reset();
    await loadPlatformOwnerDashboard();
    showComplimentaryResult(`<div class="pill ok" style="display:block;white-space:normal;padding:10px">${lines.join("<br>")}</div>`);
  });

  document.addEventListener("click", async (event) => {
    const button = event.target instanceof Element ? event.target.closest('[data-comp-action="revoke"]') : null;
    if (!button) return;
    const email = button.getAttribute("data-comp-email") || "";
    if (!email || !window.confirm(`End the complimentary plan for ${email} now? They will drop to the free plan.`)) return;
    button.disabled = true;
    const result = await apiRequest(getAppKey(), `/api/v1/platform-owner/complimentary-plans/${encodeURIComponent(email)}`, { method: "DELETE" });
    if (!result.ok) {
      button.disabled = false;
      const detail = result.payload?.detail || result.error || "Request failed";
      showComplimentaryResult(`<p class="pill warn">Could not end the plan: ${escapeHtml(String(detail))}</p>`);
      return;
    }
    await loadPlatformOwnerDashboard();
    showComplimentaryResult(`<p class="pill ok">Complimentary plan ended for ${escapeHtml(email)}.</p>`);
  });
}

const DEFAULT_MODULES_BY_ORG = {
  TEMPLE: ["temple", "accounting", "audit", "office_ai"],
  HOUSING: ["housing", "accounting", "audit", "office_ai"],
  LEGAL: ["legal", "rag", "compliance", "audit", "office_ai"],
  BUSINESS: ["business", "accounting", "gst", "inventory", "audit", "office_ai"],
  PROFESSIONAL: ["professional", "accounting", "billing", "audit", "office_ai"],
};

function renderEntitlementModules(organizationType, currentModules) {
  const org = String(organizationType || "").toUpperCase();
  const availableModules = getEntitlementModulesByOrgType()[org]
    || DEFAULT_MODULES_BY_ORG[org]
    || Array.from(currentModules);
  const selected = currentModules.size
    ? currentModules
    : new Set(DEFAULT_MODULES_BY_ORG[org] || availableModules);
  const isBusiness = org === "BUSINESS";
  const hrAddonAvailable = entitlementModules.dataset.hrInitial === "1";
  const costCentreAddonAvailable = entitlementModules.dataset.costCentreInitial === "1";
  const manufacturingAddonAvailable = entitlementModules.dataset.manufacturingInitial === "1";
  const enterpriseAddonToggles = isBusiness ? `
    <div class="enterprise-addon-toggles" style="margin-top:10px;border-top:1px solid var(--border,#333);padding-top:10px;display:grid;gap:8px;">
      <label class="checkbox-option">
        <input type="checkbox" id="entitlement-hr-addon" ${hrAddonAvailable ? "checked" : ""}>
        <span><strong>HR &amp; Payroll add-on</strong> (enterprise) — provision for this tenant</span>
      </label>
      <label class="checkbox-option">
        <input type="checkbox" id="entitlement-cost-centre-addon" ${costCentreAddonAvailable ? "checked" : ""}>
        <span><strong>Cost-Centre Accounting add-on</strong> (enterprise) — provision for this tenant</span>
      </label>
      <label class="checkbox-option">
        <input type="checkbox" id="entitlement-manufacturing-addon" ${manufacturingAddonAvailable ? "checked" : ""}>
        <span><strong>Manufacturing add-on</strong> (enterprise) — provision for this tenant</span>
      </label>
    </div>` : "";
  entitlementModules.innerHTML = availableModules.map((moduleKey) => `
    <label class="checkbox-option">
      <input type="checkbox" value="${escapeHtml(moduleKey)}" ${selected.has(moduleKey) ? "checked" : ""}>
      <span>${escapeHtml(moduleKey)}</span>
    </label>
  `).join("") + enterpriseAddonToggles;
}

function requireDeps() {
  if (!deps) {
    throw new Error("initPlatformOwnerOps() must be called before using platform-owner ops helpers");
  }
  return deps;
}

function apiRequest(...args) { return requireDeps().apiRequest(...args); }
function renderJson(...args) { return requireDeps().renderJson(...args); }
function escapeHtml(...args) { return requireDeps().escapeHtml(...args); }
function loadPlatformOwnerDashboard(...args) { return requireDeps().loadPlatformOwnerDashboard(...args); }
function syncPlatformNavActiveState(...args) { return requireDeps().syncPlatformNavActiveState(...args); }
function renderPlatformDashboard(...args) { return requireDeps().renderPlatformDashboard(...args); }
function emptyPlatformDashboardPayload(...args) { return requireDeps().emptyPlatformDashboardPayload(...args); }
function getAppKey() { return requireDeps().getAppKey(); }
function getEntitlementModulesByOrgType() { return requireDeps().getEntitlementModulesByOrgType(); }
function getLastPlatformOwnerDashboard() { return requireDeps().getLastPlatformOwnerDashboard(); }
function setCurrentExperience(value) { requireDeps().setCurrentExperience(value); }
function setActivePlatformWorkspace(value) { requireDeps().setActivePlatformWorkspace(value); }

export async function approveOnboardingRequest(requestId) {
  if (!requestId) {
    return;
  }
  const confirmed = window.confirm(
    `Approve onboarding request ${requestId}?\n\nThis creates the organisation and its admin login, and emails a temporary password to the admin.`
  );
  if (!confirmed) {
    return;
  }

  const result = await apiRequest(getAppKey(), `/api/v1/onboarding-requests/${encodeURIComponent(requestId)}/approve`, {
    method: "POST",
    body: JSON.stringify({}),
  });
  renderJson(apiOutput, { approve_onboarding_request: result });
  await loadPlatformOwnerDashboard();
  if (!result.ok) {
    showOnboardingResult(`<strong>Approval failed:</strong> ${escapeHtml(apiErrorText(result))}`, "warn");
    return;
  }
  const data = result.payload || {};
  const lines = [
    `<strong>Approved.</strong> Organisation <code>${escapeHtml(data.tenant_id || "")}</code> created.`,
    `Login ID: <code>${escapeHtml(data.admin_email || "")}</code> · Temporary password: <code>${escapeHtml(data.temporary_password || "")}</code> (shown once; they must change it at first login).`,
    data.email_sent
      ? "Login details were emailed to the admin."
      : `Email <strong>not</strong> sent${data.email_error ? ` (${escapeHtml(data.email_error)})` : ""} — share the details yourself.`,
  ];
  showOnboardingResult(lines.join("<br>"), "ok");
}

export async function rejectOnboardingRequest(requestId) {
  if (!requestId) {
    return;
  }
  const reason = String(window.prompt(`Reason for rejecting ${requestId}`) || "").trim();
  if (reason.length < 3) {
    return;
  }

  const result = await apiRequest(getAppKey(), `/api/v1/onboarding-requests/${encodeURIComponent(requestId)}/reject`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
  renderJson(apiOutput, { reject_onboarding_request: result });
  await loadPlatformOwnerDashboard();
}

export function openTenantEntitlementsDialog(button) {
  const tenantId = button.getAttribute("data-tenant-id") || "";
  if (!tenantId) {
    return;
  }
  const tenantLabel = button.getAttribute("data-tenant-label") || tenantId;
  const currentStatus = button.getAttribute("data-tenant-status") || "active";
  const organizationType = String(button.getAttribute("data-organization-type") || "BUSINESS").toUpperCase();
  const currentPlan = button.getAttribute("data-subscription-plan") || "free";
  const currentModules = new Set(
    String(button.getAttribute("data-enabled-modules") || "")
      .split(",")
      .map((item) => item.trim().toLowerCase())
      .filter(Boolean)
  );
  const currentAppKey = String(button.getAttribute("data-app-keys") || "")
    .split(",")
    .map((item) => item.trim().toLowerCase())
    .filter(Boolean)[0] || "";

  entitlementTenantId.value = tenantId;
  entitlementTenantLabel.textContent = `${tenantLabel} (${organizationType || "tenant"})`;
  if (entitlementOrgType) {
    entitlementOrgType.value = organizationType;
  }
  if (entitlementAppKey) {
    const defaults = {
      TEMPLE: "mandirmitra",
      HOUSING: "gruhamitra",
      LEGAL: "legalmitra",
      BUSINESS: "mitrabooks",
      PROFESSIONAL: "mitrabooks",
    };
    entitlementAppKey.value = currentAppKey || defaults[organizationType] || "mitrabooks";
  }
  entitlementPlan.value = currentPlan;
  entitlementStatus.value = currentStatus;
  entitlementStatus.dataset.currentStatus = currentStatus;
  entitlementModules.dataset.hrInitial = button.getAttribute("data-hr-addon-available") === "1" ? "1" : "0";
  entitlementModules.dataset.costCentreInitial = button.getAttribute("data-cost-centre-addon-available") === "1" ? "1" : "0";
  entitlementModules.dataset.manufacturingInitial = button.getAttribute("data-manufacturing-addon-available") === "1" ? "1" : "0";
  renderEntitlementModules(organizationType, currentModules);

  entitlementDialog.showModal();
}

export async function submitTenantEntitlements() {
  const tenantId = entitlementTenantId.value;
  const subscriptionPlan = entitlementPlan.value;
  const tenantStatus = entitlementStatus.value;
  const currentTenantStatus = entitlementStatus.dataset.currentStatus || "active";
  const enabledModules = Array.from(entitlementModules.querySelectorAll('input[type="checkbox"][value]:checked'))
    .map((input) => input.value)
    .filter(Boolean);
  if (!tenantId || enabledModules.length === 0) {
    return;
  }
  const statusResult = tenantStatus === currentTenantStatus ? null : await apiRequest(
    getAppKey(),
    `/api/v1/tenants/${encodeURIComponent(tenantId)}/status`,
    {
      method: "PATCH",
      body: JSON.stringify({ status: tenantStatus }),
    }
  );
  if (statusResult && !statusResult.ok) {
    renderJson(apiOutput, { update_tenant_status: statusResult });
    return;
  }

  const result = await apiRequest(getAppKey(), `/api/v1/tenants/${encodeURIComponent(tenantId)}/entitlements`, {
    method: "PATCH",
    body: JSON.stringify({
      subscription_plan: subscriptionPlan,
      enabled_modules: enabledModules,
      organization_type: entitlementOrgType ? String(entitlementOrgType.value || "").trim().toUpperCase() : undefined,
      app_keys: entitlementAppKey && entitlementAppKey.value
        ? [String(entitlementAppKey.value).trim().toLowerCase()]
        : undefined,
    }),
  });

  // Provision / revoke enterprise add-ons if toggles changed (super_admin only).
  let hrResult = null;
  let costCentreResult = null;
  let manufacturingResult = null;
  const hrCheckbox = document.getElementById("entitlement-hr-addon");
  if (hrCheckbox) {
    const hrWanted = !!hrCheckbox.checked;
    const hrInitial = entitlementModules.dataset.hrInitial === "1";
    if (hrWanted !== hrInitial) {
      hrResult = await apiRequest(getAppKey(), `/api/v1/platform-owner/tenants/${encodeURIComponent(tenantId)}/hr-addon`, {
        method: "PUT",
        body: JSON.stringify({ available: hrWanted }),
      });
    }
  }
  const costCentreCheckbox = document.getElementById("entitlement-cost-centre-addon");
  if (costCentreCheckbox) {
    const wanted = !!costCentreCheckbox.checked;
    const initial = entitlementModules.dataset.costCentreInitial === "1";
    if (wanted !== initial) {
      costCentreResult = await apiRequest(getAppKey(), `/api/v1/platform-owner/tenants/${encodeURIComponent(tenantId)}/addon/cost-centre`, {
        method: "PUT",
        body: JSON.stringify({ available: wanted }),
      });
    }
  }
  const manufacturingCheckbox = document.getElementById("entitlement-manufacturing-addon");
  if (manufacturingCheckbox) {
    const wanted = !!manufacturingCheckbox.checked;
    const initial = entitlementModules.dataset.manufacturingInitial === "1";
    if (wanted !== initial) {
      manufacturingResult = await apiRequest(getAppKey(), `/api/v1/platform-owner/tenants/${encodeURIComponent(tenantId)}/addon/manufacturing`, {
        method: "PUT",
        body: JSON.stringify({ available: wanted }),
      });
    }
  }

  renderJson(apiOutput, {
    update_tenant_status: statusResult,
    update_tenant_entitlements: result,
    hr_addon: hrResult,
    cost_centre_addon: costCentreResult,
    manufacturing_addon: manufacturingResult,
  });
  entitlementDialog.close();
  await loadPlatformOwnerDashboard();
}

export async function setPlatformWorkspace(workspace) {
  setCurrentExperience("platform");
  setActivePlatformWorkspace(workspace || "dashboard");
  syncPlatformNavActiveState();
  dashboardPreview.innerHTML = renderPlatformDashboard(getLastPlatformOwnerDashboard() || emptyPlatformDashboardPayload());
  const directoryLoad = workspace === "tenants" ? loadTenantDirectory() : null;
  await loadPlatformOwnerDashboard();
  if (directoryLoad) await directoryLoad;
}

