/**
 * Pure Node 24 built-in unit tests for Phase 3E frontend acceptance (zero external test dependencies).
 * Covers FE-R02, FE-R03, FE-03, FE-F01, FE-F02, FE-F03, FE-F05, and FE-F06 filename sanitization.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { formatInrExact, formatPctExact, sanitizeExportFilename } from "../src/lib/format.ts";
import { parseHashRoute } from "../src/lib/router.ts";
import {
  INITIAL_STATE,
  appReducer,
  buildUploadContextKey,
  classifyAuthFailure,
  deriveCustomerState,
} from "../src/lib/state.ts";
import {
  ContractValidationError,
  MAX_WORKBOOK_UPLOAD_BYTES,
  WORKBOOK_TOO_LARGE_MESSAGE,
  assertReportIdentity,
  expectRecordWithKeys,
  parseBusinessBriefResponse,
  parseCfoIntelligence,
  parseMemberListResponse,
  parseOnboardingStatus,
  parseSessionInfo,
  parseWorkspaceAgentListResponse,
  validateWorkbookFileSize,
} from "../src/lib/validators.ts";

function makeSession(sessionId = "s1") {
  return {
    user: {
      id: "u1",
      email: "owner@example.test",
      full_name: "Owner",
      status: "active",
      email_verified: true,
    },
    session: {
      session_id: sessionId,
      provider_session_id: "ps-1",
      status: "active",
      authenticated_at: "2026-12-14T10:00:00Z",
      expires_at: "2026-12-14T11:00:00Z",
    },
  };
}

function makeWorkspace(id, name, role = "owner", entitled = true) {
  return {
    id,
    workspace_id: id,
    name,
    slug: id,
    country_code: "IN",
    base_currency: "INR",
    timezone: "Asia/Kolkata",
    locale: "en-IN",
    fy_start_month: 4,
    my_role: role,
    role,
    created_at: "2026-12-14T10:00:00Z",
    agents: [
      {
        agent_key: "cfo_agent",
        display_name: "CFO Agent",
        catalogue_status: "active",
        entitled,
        entitlement_status: entitled ? "trial" : null,
        execution_permitted: entitled && role !== "viewer",
        execution_engine_available: false,
        can_execute: false,
      },
    ],
    cfo_agent_entitled: entitled,
    cfo_execution_engine_available: false,
  };
}

function makeOnboarding(workspaces) {
  return {
    stage: workspaces.length === 0 ? "workspace_required" : workspaces.some((w) => w.cfo_agent_entitled) ? "ready_for_agent_setup" : "pending_entitlement",
    has_active_workspace: workspaces.length > 0,
    has_entitled_agent: workspaces.some((w) => w.cfo_agent_entitled),
    onboarding_complete: workspaces.some((w) => w.cfo_agent_entitled),
    cfo_execution_engine_available: false,
    workspaces,
  };
}

test("FE-R03: exact string-based INR formatting preserves extreme Decimal precision & missing vs zero", () => {
  assert.equal(formatInrExact("9999999999999999.99"), "\u20b99,99,99,99,99,99,99,999.99");
  assert.equal(formatInrExact("0.00"), "\u20b90.00");
  assert.equal(formatInrExact("-125000.50"), "\u2212\u20b91,25,000.50");
  assert.equal(formatInrExact("850000"), "\u20b98,50,000.00");
  assert.equal(formatInrExact(null), "Not provided");
  assert.equal(formatInrExact(null, "N/A"), "N/A");
  assert.equal(formatPctExact("39.99"), "39.99%");
  assert.equal(formatPctExact("0.00"), "0.00%");
  assert.equal(formatPctExact(null), "N/A");
});

test("FE-F06: export filename sanitization strips traversal and unsafe characters", () => {
  assert.equal(sanitizeExportFilename("../evil brief?.md"), "evil_brief_.md");
  assert.equal(sanitizeExportFilename("..\\..\\secret\\brief:2026.md"), "secret_brief_2026.md");
  assert.equal(sanitizeExportFilename("sanmitra_cfo_brief_CO1_2026-12-14_v1.md"), "sanmitra_cfo_brief_CO1_2026-12-14_v1.md");
});

test("FE-03: hash router enforces strict route allowlist and blocks arbitrary redirects", () => {
  assert.deepEqual(parseHashRoute("#/receivables"), { route: "receivables", unknown: false });
  assert.deepEqual(parseHashRoute(""), { route: "dashboard", unknown: false });
  assert.deepEqual(parseHashRoute("#/https://evil.test"), { route: "dashboard", unknown: true });
  assert.deepEqual(parseHashRoute("#/token=secret"), { route: "dashboard", unknown: true });
  assert.deepEqual(parseHashRoute("#/upload"), { route: "upload", unknown: false });
});

test("FE-F01: upload context key isolates state across session, workspace, role, and entitlement", () => {
  const k1 = buildUploadContextKey("s1", "ws-a", "owner", true);
  assert.notEqual(k1, buildUploadContextKey("s2", "ws-a", "owner", true));
  assert.notEqual(k1, buildUploadContextKey("s1", "ws-b", "owner", true));
  assert.notEqual(k1, buildUploadContextKey("s1", "ws-a", "viewer", true));
  assert.notEqual(k1, buildUploadContextKey("s1", "ws-a", "owner", false));
});

test("FE-F02: reducer discards stale success and error callbacks across session/workspace/request changes", () => {
  const authed = appReducer(INITIAL_STATE, {
    type: "SET_AUTH",
    token: "tok-1",
    session: makeSession("s1"),
    onboarding: makeOnboarding([makeWorkspace("ws-1", "Company A"), makeWorkspace("ws-2", "Company B")]),
  });
  const sGen1 = authed.sessionGeneration;
  const g1 = authed.generation;

  const switched = appReducer(authed, { type: "SELECT_WORKSPACE", workspaceId: "ws-2" });
  const afterStaleSuccess = appReducer(switched, {
    type: "APPLY_UPLOADS_DATA",
    sessionGeneration: sGen1,
    generation: g1,
    requestId: 1,
    workspaceId: "ws-1",
    uploads: [{ upload_id: "u-stale", status: "accepted", report_eligible: true }],
    total: 1,
    offset: 0,
  });
  assert.equal(afterStaleSuccess.uploads.length, 0);
  assert.equal(afterStaleSuccess.activeWorkspaceId, "ws-2");

  const afterStaleError = appReducer(switched, {
    type: "APPLY_UPLOADS_ERROR",
    sessionGeneration: sGen1,
    generation: g1,
    requestId: 2,
    workspaceId: "ws-1",
    error: "Stale error should be ignored",
    revoked: true,
  });
  assert.equal(afterStaleError.accessRevoked, false);
  assert.equal(afterStaleError.error, null);

  // Concurrent request ordering within the same workspace: older requestId cannot overwrite newer one.
  const newerApplied = appReducer(switched, {
    type: "APPLY_UPLOADS_DATA",
    sessionGeneration: switched.sessionGeneration,
    generation: switched.generation,
    requestId: 5,
    workspaceId: "ws-2",
    uploads: [{ upload_id: "u-new", status: "accepted", report_eligible: true }],
    total: 1,
    offset: 0,
  });
  const olderArrivedLate = appReducer(newerApplied, {
    type: "APPLY_UPLOADS_DATA",
    sessionGeneration: switched.sessionGeneration,
    generation: switched.generation,
    requestId: 4,
    workspaceId: "ws-2",
    uploads: [{ upload_id: "u-old", status: "accepted", report_eligible: true }],
    total: 1,
    offset: 0,
  });
  assert.equal(olderArrivedLate.uploads[0].upload_id, "u-new");

  // Logout clears everything and blocks late responses from prior session.
  const loggedOut = appReducer(newerApplied, { type: "CLEAR_ALL" });
  const afterLogoutStale = appReducer(loggedOut, {
    type: "APPLY_UPLOADS_DATA",
    sessionGeneration: sGen1,
    generation: newerApplied.generation,
    requestId: 99,
    workspaceId: "ws-2",
    uploads: [{ upload_id: "u-leak", status: "accepted", report_eligible: true }],
    total: 1,
    offset: 0,
  });
  assert.equal(afterLogoutStale.token, null);
  assert.equal(afterLogoutStale.uploads.length, 0);
});

test("FE-F02: onboarding revalidation clears financial state when entitlement or workspace is revoked", () => {
  const authed = appReducer(INITIAL_STATE, {
    type: "SET_AUTH",
    token: "tok-1",
    session: makeSession("s1"),
    onboarding: makeOnboarding([makeWorkspace("ws-1", "Company A", "owner", true)]),
  });
  const withUploads = appReducer(authed, {
    type: "APPLY_UPLOADS_DATA",
    sessionGeneration: authed.sessionGeneration,
    generation: authed.generation,
    requestId: 1,
    workspaceId: "ws-1",
    uploads: [{ upload_id: "u-1", status: "accepted", report_eligible: true }],
    total: 1,
    offset: 0,
  });
  const revoked = appReducer(withUploads, {
    type: "UPDATE_ONBOARDING",
    sessionGeneration: authed.sessionGeneration,
    onboarding: makeOnboarding([makeWorkspace("ws-1", "Company A", "owner", false)]),
  });
  assert.equal(revoked.uploads.length, 0);
  assert.equal(revoked.activeUploadId, null);
  assert.equal(revoked.accessRevoked, true);
  assert.equal(deriveCustomerState(revoked), "access_revoked");
});

test("FE-F03: customer state derivation and auth error classification", () => {
  assert.equal(deriveCustomerState(INITIAL_STATE), "unauthenticated");
  assert.equal(deriveCustomerState({ ...INITIAL_STATE, sessionExpired: true }), "session_expired");
  assert.equal(classifyAuthFailure(401, "financial_report"), "session_expired");
  assert.equal(classifyAuthFailure(403, "financial_report"), "access_revoked");
  assert.equal(classifyAuthFailure(404, "financial_report"), "missing_resource");
  assert.equal(classifyAuthFailure(404, "workspace_meta"), "access_revoked");
  assert.equal(classifyAuthFailure(503, "financial_list"), "service_unavailable");

  const noWs = appReducer(INITIAL_STATE, {
    type: "SET_AUTH",
    token: "tok",
    session: makeSession(),
    onboarding: makeOnboarding([]),
  });
  assert.equal(deriveCustomerState(noWs), "workspace_required");

  const pending = appReducer(INITIAL_STATE, {
    type: "SET_AUTH",
    token: "tok",
    session: makeSession(),
    onboarding: makeOnboarding([makeWorkspace("ws-1", "Pending Co", "owner", false)]),
  });
  assert.equal(deriveCustomerState(pending), "pending_entitlement");

  const ready = appReducer(INITIAL_STATE, {
    type: "SET_AUTH",
    token: "tok",
    session: makeSession(),
    onboarding: makeOnboarding([makeWorkspace("ws-1", "Ready Co", "viewer", true)]),
  });
  assert.equal(deriveCustomerState(ready), "entitled_ready");

  // Never-entitled workspace metadata (entitlement_status: null) stays pending_entitlement, NOT access_revoked.
  const pendingMeta = appReducer(pending, {
    type: "APPLY_META_DATA",
    sessionGeneration: pending.sessionGeneration,
    generation: pending.generation,
    requestId: 1,
    workspaceId: "ws-1",
    members: [],
    membersTotal: 0,
    agents: [
      {
        agent_id: "a1",
        agent_key: "cfo_agent",
        display_name: "CFO Agent",
        description: "desc",
        catalogue_status: "active",
        entitled: false,
        execution_permitted: false,
        execution_engine_available: false,
        can_execute: false,
        can_view_reports: false,
        entitlement_status: null,
        valid_from: null,
        valid_until: null,
      },
    ],
  });
  assert.equal(pendingMeta.accessRevoked, false);
  assert.equal(deriveCustomerState(pendingMeta), "pending_entitlement");
});

test("FE-F05: runtime validators match real backend Pydantic schemas and fail closed on invalid payloads", () => {
  const parsedSession = parseSessionInfo(makeSession("sess-abc"));
  assert.equal(parsedSession.session.session_id, "sess-abc");
  assert.throws(() => parseSessionInfo({ session_id: "flat", user: makeSession().user }), ContractValidationError);

  const rawOnboarding = {
    stage: "pending_entitlement",
    has_active_workspace: true,
    has_entitled_agent: false,
    onboarding_complete: false,
    cfo_execution_engine_available: false,
    workspaces: [
      {
        id: "ws-1",
        name: "Test Co",
        slug: "test-co",
        country_code: "IN",
        base_currency: "INR",
        timezone: "Asia/Kolkata",
        locale: "en-IN",
        fy_start_month: 4,
        my_role: "owner",
        created_at: "2026-12-14T10:00:00Z",
        agents: [],
      },
    ],
  };
  const onb = parseOnboardingStatus(rawOnboarding);
  assert.equal(onb.workspaces[0].workspace_id, "ws-1");
  assert.equal(onb.workspaces[0].role, "owner");
  assert.throws(() => parseOnboardingStatus({ stage: "invalid", workspaces: [] }), ContractValidationError);

  const members = parseMemberListResponse({
    items: [
      {
        id: "m1",
        user_id: "u1",
        role: "owner",
        status: "active",
        display_name: "Founder",
        email: "founder@example.test",
        joined_at: "2026-12-14T10:00:00Z",
        updated_at: "2026-12-14T10:00:00Z",
      },
    ],
    total: 1,
  });
  assert.equal(members.items.length, 1);
  assert.throws(() => parseMemberListResponse({ members: [] }), ContractValidationError);

  const agents = parseWorkspaceAgentListResponse({
    workspace_id: "ws-1",
    my_role: "owner",
    items: [
      {
        agent_id: "a1",
        agent_key: "cfo_agent",
        display_name: "CFO Agent",
        description: "desc",
        catalogue_status: "active",
        entitled: true,
        execution_permitted: true,
        execution_engine_available: false,
        can_execute: false,
        can_view_reports: true,
        entitlement_status: "trial",
        valid_from: null,
        valid_until: null,
      },
    ],
  });
  assert.equal(agents.items[0].agent_key, "cfo_agent");
  assert.throws(() => parseWorkspaceAgentListResponse({ agents: [] }), ContractValidationError);
});

test("FE-P02: nested financial validators enforce lineage equality, identity match, and fail closed", () => {
  const lineage = {
    workspace_id: "ws-1",
    upload_id: "up-1",
    upload_version: 1,
    content_sha256: "a".repeat(64),
    contract_version: "1.0.0",
    parser_version: "1.0.0",
    company_id: "SM-1",
    company_name: "Test Co",
    as_of_date: "2026-12-14",
    financial_year_start: "2026-04-01",
    currency: "INR",
    evaluation_date: "2026-12-14",
    is_historical_eval_override: false,
    utc_current_date: "2026-12-14",
    intelligence_engine_version: "1.0.0",
    risk_policy_version: "1.0.0",
    business_brief_version: "1.0.0",
  };
  const side = {
    total_outstanding: "100.00",
    item_count: 1,
    confirmed_overdue: { count: 0, total: "0.00", share_pct: "0.00" },
    due_today: { count: 0, total: "0.00" },
    not_yet_due: { count: 1, total: "100.00" },
    due_date_unknown: { count: 0, total: "0.00", share_pct: "0.00" },
    aging_buckets: {
      "1_30": { label: "1-30", count: 0, total: "0.00" },
      "31_60": { label: "31-60", count: 0, total: "0.00" },
      "61_90": { label: "61-90", count: 0, total: "0.00" },
      "91_plus": { label: "91+", count: 0, total: "0.00" },
    },
    upcoming_horizons: {
      "7d": { horizon_days: 7, count: 1, total: "100.00", definition: "next 7d" },
      "14d": { horizon_days: 14, count: 1, total: "100.00", definition: "next 14d" },
      "30d": { horizon_days: 30, count: 1, total: "100.00", definition: "next 30d" },
    },
    concentration: { basis: "outstanding", disclosure: "d", party_count: 1, top_1_share_pct: "100.00", top_3_share_pct: "100.00", top_5_share_pct: "100.00", top_parties: [{ party: "A", amount: "100.00", share_pct: "100.00" }] },
    top_overdue: [],
  };
  const intel = {
    lineage,
    data_quality: { ar_reconciliation_status: "reconciled", ap_reconciliation_status: "reconciled", reconciliation_note: "ok", staleness_days: 0, historical_staleness_days: 0, current_staleness_days: 0, is_future_dated_snapshot: false, is_currently_future_dated_snapshot: false, is_historical_eval_override: false, unsupported_transactions_note: "none" },
    cash_and_liquidity: { reported_cash_and_bank: "500.00", disclaimer: "d", horizons: { "7d": { horizon_days: 7, identified_obligations: "0.00", components: { overdue_payables: "0.00", payables_due_today: "0.00", future_payables_in_horizon: "0.00" }, scheduled_receivables_in_horizon: "100.00", cash_coverage_ratio: null, cash_coverage_pct: null, indicative_funding_gap: "0.00" }, "14d": { horizon_days: 14, identified_obligations: "0.00", components: { overdue_payables: "0.00", payables_due_today: "0.00", future_payables_in_horizon: "0.00" }, scheduled_receivables_in_horizon: "100.00", cash_coverage_ratio: null, cash_coverage_pct: null, indicative_funding_gap: "0.00" }, "30d": { horizon_days: 30, identified_obligations: "0.00", components: { overdue_payables: "0.00", payables_due_today: "0.00", future_payables_in_horizon: "0.00" }, scheduled_receivables_in_horizon: "100.00", cash_coverage_ratio: null, cash_coverage_pct: null, indicative_funding_gap: "0.00" } } },
    receivables: side,
    payables: side,
    working_capital_exposure: { net_trade_exposure: "0.00", note: "n" },
    fytd_performance: { available: false, income_fytd: null, expense_fytd: null, indicative_surplus_deficit: null, indicative_margin_pct: null, label: "N/A" },
    statutory_exposure: { gst_payable: null, gst_registration_type: null, note: "n" },
    risks: [{ code: "R1", severity: "low", observed_value: "0", threshold: "1", explanation: "ok", policy_note: "p" }],
    management_actions: [{ priority: "low", code: "M1", action: "review" }],
    unsupported_metrics_excluded: [],
    accuracy_disclosure: "disc",
  };
  const parsed = parseCfoIntelligence(intel);
  assertReportIdentity("ws-1", "up-1", parsed);
  assert.throws(() => assertReportIdentity("ws-1", "up-WRONG", parsed), ContractValidationError);
  assert.throws(
    () => parseBusinessBriefResponse({ lineage: { ...lineage, upload_id: "up-MISMATCH" }, format_version: "1.0.0", intelligence: intel, markdown: "# m", plain_text: "p" }),
    ContractValidationError,
  );
  const badRisk = { ...intel, risks: [{ code: "R1", severity: "critical", observed_value: "0", threshold: "1", explanation: "bad", policy_note: "p" }] };
  assert.throws(() => parseCfoIntelligence(badRisk), ContractValidationError);
});

test("BA-GAP-01: client-side workbook size validation enforces exact 5 MiB limit", () => {
  assert.equal(MAX_WORKBOOK_UPLOAD_BYTES, 5 * 1024 * 1024);
  // Below limit
  assert.equal(validateWorkbookFileSize(1024), null);
  assert.equal(validateWorkbookFileSize(MAX_WORKBOOK_UPLOAD_BYTES - 1), null);
  // Exactly at limit
  assert.equal(validateWorkbookFileSize(MAX_WORKBOOK_UPLOAD_BYTES), null);
  // One byte above limit
  assert.equal(validateWorkbookFileSize(MAX_WORKBOOK_UPLOAD_BYTES + 1), WORKBOOK_TOO_LARGE_MESSAGE);
  // Oversized selection followed by valid selection recovers cleanly
  const oversizedResult = validateWorkbookFileSize(MAX_WORKBOOK_UPLOAD_BYTES + 65536);
  assert.equal(oversizedResult, WORKBOOK_TOO_LARGE_MESSAGE);
  const validFollowUpResult = validateWorkbookFileSize(4096);
  assert.equal(validFollowUpResult, null);
});

test("FE-P01: FAIL_CLOSED_REVALIDATE clears access even when activeUploadId is null", () => {
  const authed = appReducer(INITIAL_STATE, {
    type: "SET_AUTH",
    token: "tok-1",
    session: {
      user: { id: "u-1", email: "a@b.test", full_name: "A", status: "active", email_verified: true },
      session: { session_id: "s-1", provider_session_id: "ps-1", status: "active", authenticated_at: "2026-12-25T00:00:00Z", expires_at: "2026-12-26T00:00:00Z" },
    },
    onboarding: {
      stage: "ready_for_agent_setup",
      has_active_workspace: true,
      has_entitled_agent: true,
      onboarding_complete: true,
      workspaces: [{ workspace_id: "w-1", name: "Co", slug: "co", role: "owner", membership_status: "active", cfo_agent_entitled: true }],
    },
  });
  assert.equal(authed.activeUploadId, null);
  const failed = appReducer(authed, {
    type: "FAIL_CLOSED_REVALIDATE",
    sessionGeneration: authed.sessionGeneration,
    error: "Unable to verify continued workspace authorization. Sensitive reports have been cleared.",
  });
  assert.equal(failed.accessRevoked, true);
  assert.equal(failed.serviceUnavailable, true);
  assert.equal(failed.generation, authed.generation + 1);
  // Stale sessionGeneration must be ignored.
  const stale = appReducer(authed, {
    type: "FAIL_CLOSED_REVALIDATE",
    sessionGeneration: authed.sessionGeneration - 1,
    error: "stale",
  });
  assert.equal(stale.accessRevoked, false);
});

test("FE-F05: expectRecordWithKeys fails closed on non-objects, arrays, and missing keys", () => {
  const ok = expectRecordWithKeys({ engine_version: "1.0.0", currency: "INR" }, ["engine_version", "currency"], "sample");
  assert.equal(ok.currency, "INR");
  assert.throws(() => expectRecordWithKeys(null, ["a"], "sample"), ContractValidationError);
  assert.throws(() => expectRecordWithKeys(["a"], ["0"], "sample"), ContractValidationError);
  assert.throws(() => expectRecordWithKeys({ a: 1 }, ["a", "b"], "sample"), ContractValidationError);
});

