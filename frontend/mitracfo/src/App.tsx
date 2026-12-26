/**
 * SanMitra AgentCloud — Phase 3E CFO Platform Shell.
 * FE-F01: Keyed UploadWizard scoped to session + workspace + role + entitlement.
 * FE-F02: Layered authorization lifecycle, stale error/success guards, bounded focus/nav revalidation.
 * FE-F03: Explicit customer states, independent metadata vs financial fetching, role-aware nav.
 * FE-F04: Dev/pilot Bearer token login strictly gated behind fail-closed env check.
 * FE-F08: Founder-approved SanMitra AgentCloud logo (tagline kept separate visually/in-app).
 */

import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { ActionsView } from "./components/ActionsView";
import { BoardPackView } from "./components/BoardPackView";
import { BriefView } from "./components/BriefView";
import { ComplianceView } from "./components/ComplianceView";
import { DiagnosticsAccountingView } from "./components/DiagnosticsAccountingView";
import { TransformPartnerView } from "./components/TransformPartnerView";
import { CapexCorpFinView } from "./components/CapexCorpFinView";
import { CostStrategyView } from "./components/CostStrategyView";
import { PlanningKpiView } from "./components/PlanningKpiView";
import { RiskGrowthView } from "./components/RiskGrowthView";
import { TreasuryWcView } from "./components/TreasuryWcView";
import {
  ExecutiveDashboard,
  LiquidityView,
  RisksView,
  SettingsView,
  SideIntelligenceView,
  SnapshotHistory,
  UploadWizard,
} from "./components/Modules";
import {
  ApiError,
  createOnboardingWorkspace,
  createOrVerifySession,
  fetchBusinessBrief,
  fetchCfoIntelligence,
  fetchOnboardingStatus,
  fetchUploads,
  fetchWorkspaceAgents,
  fetchWorkspaceMembers,
  logoutSession,
} from "./lib/apiClient";
import { buildHashRoute, parseHashRoute } from "./lib/router";
import {
  INITIAL_STATE,
  UPLOADS_PAGE_SIZE,
  appReducer,
  buildUploadContextKey,
  classifyAuthFailure,
  deriveCustomerState,
} from "./lib/state";
import type { RouteId } from "./types";

/** FE-F04: Fail-closed environment gate for developer/pilot token-entry authentication. */
const DEV_TOKEN_AUTH_ENABLED =
  import.meta.env.DEV || import.meta.env.VITE_ENABLE_DEV_TOKEN_AUTH === "true";

/** Minimum interval between automatic focus/navigation revalidation checks (ms). */
const REVALIDATE_COOLDOWN_MS = 15_000;
/** FD-3F-04 / FE-P01: Bounded periodic revalidation while sensitive financial reports remain visible & tab active. */
const PERIODIC_REVALIDATE_MS = 60_000;
/** Max consecutive network failures before concealing sensitive financial reports until auth is re-verified. */
const MAX_CONSECUTIVE_REVALIDATE_FAILURES = 2;
/** Auto-logout after 5 minutes of complete UI inactivity. */
const IDLE_TIMEOUT_MS = 5 * 60 * 1000;

const NAV_GROUPS: ReadonlyArray<{ group: string; items: ReadonlyArray<{ id: RouteId; label: string }> }> = [
  {
    group: "Overview & Diagnostics",
    items: [
      { id: "dashboard", label: "Executive Dashboard" },
      { id: "diagnostics-accounting", label: "Diagnostics & Acct" },
      { id: "upload", label: "Upload Workbook" },
      { id: "history", label: "Snapshot History" },
    ],
  },
  {
    group: "Cash & Working Capital",
    items: [
      { id: "receivables", label: "Receivables" },
      { id: "payables", label: "Payables" },
      { id: "liquidity", label: "Cash & Liquidity" },
      { id: "treasury", label: "Treasury & WC" },
    ],
  },
  {
    group: "Planning & Strategy",
    items: [
      { id: "planning", label: "Planning & KPIs" },
      { id: "cost-strategy", label: "Cost & Strategy" },
      { id: "capex-finance", label: "CapEx & Finance" },
      { id: "transform-partnering", label: "Transform & Partner" },
    ],
  },
  {
    group: "Risk, Compliance & Actions",
    items: [
      { id: "risk-growth", label: "Risk & Growth" },
      { id: "risks", label: "Risk Indicators" },
      { id: "actions", label: "Warnings & Actions" },
      { id: "compliance", label: "Compliance" },
    ],
  },
  {
    group: "Board & Governance",
    items: [
      { id: "brief", label: "Business Brief" },
      { id: "board-pack", label: "Board Pack" },
      { id: "settings", label: "Workspace & Settings" },
    ],
  },
];

export default function App() {
  const [state, dispatch] = useReducer(appReducer, INITIAL_STATE);
  const [route, setRoute] = useState<RouteId>(() => parseHashRoute(window.location.hash).route);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [tokenInput, setTokenInput] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [wsName, setWsName] = useState("");
  const [wsSlug, setWsSlug] = useState("");
  const [wsBusy, setWsBusy] = useState(false);

  const authAbortRef = useRef<AbortController | null>(null);
  const metaAbortRef = useRef<AbortController | null>(null);
  const uploadsAbortRef = useRef<AbortController | null>(null);
  const reportAbortRef = useRef<AbortController | null>(null);
  const wsCreateAbortRef = useRef<AbortController | null>(null);
  const mobileMenuBtnRef = useRef<HTMLButtonElement | null>(null);

  const authReqSeqRef = useRef(0);
  const metaReqSeqRef = useRef(0);
  const uploadsReqSeqRef = useRef(0);
  const reportReqSeqRef = useRef(0);
  const lastRevalidateRef = useRef(0);
  const revalidatingRef = useRef(false);
  const revalidateFailuresRef = useRef(0);

  // Mirror current generation keys in refs so async callbacks can never resurrect logged-out or stale sessions.
  const sessionGenRef = useRef(state.sessionGeneration);
  const genRef = useRef(state.generation);
  const tokenRef = useRef(state.token);
  const activeWsRef = useRef(state.activeWorkspaceId);
  const activeUploadRef = useRef(state.activeUploadId);
  sessionGenRef.current = state.sessionGeneration;
  genRef.current = state.generation;
  tokenRef.current = state.token;
  activeWsRef.current = state.activeWorkspaceId;
  activeUploadRef.current = state.activeUploadId;

  useEffect(() => {
    const onHash = () => setRoute(parseHashRoute(window.location.hash).route);
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileMenuOpen(false);
        mobileMenuBtnRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileMenuOpen]);

  // Auto-logout after 5 minutes of static screen inactivity while keeping active users signed in.
  useEffect(() => {
    if (!state.token || !state.session) return;
    const handleIdleTimeout = () => {
      const tok = tokenRef.current;
      abortAllInFlight();
      dispatch({
        type: "CLEAR_ALL",
        sessionExpired: true,
        error: "Signed out due to 5 minutes of inactivity. Please sign in again.",
      });
      if (tok && !import.meta.env.DEV) void logoutSession(tok);
    };

    let timerId = window.setTimeout(handleIdleTimeout, IDLE_TIMEOUT_MS);

    const resetIdle = () => {
      window.clearTimeout(timerId);
      timerId = window.setTimeout(handleIdleTimeout, IDLE_TIMEOUT_MS);
    };

    const events: Array<keyof WindowEventMap> = ["mousemove", "mousedown", "keydown", "scroll", "touchstart", "click"];
    for (const ev of events) {
      window.addEventListener(ev, resetIdle, { passive: true });
    }
    return () => {
      window.clearTimeout(timerId);
      for (const ev of events) {
        window.removeEventListener(ev, resetIdle);
      }
    };
  }, [state.token, state.session]);

  const abortAllInFlight = useCallback(() => {
    authAbortRef.current?.abort();
    metaAbortRef.current?.abort();
    uploadsAbortRef.current?.abort();
    reportAbortRef.current?.abort();
    wsCreateAbortRef.current?.abort();
  }, []);

  const revalidateOnboarding = useCallback(async (force = false): Promise<boolean> => {
    const tok = tokenRef.current;
    if (!tok) return false;
    if (revalidatingRef.current) return false;
    const now = Date.now();
    if (!force && now - lastRevalidateRef.current < REVALIDATE_COOLDOWN_MS) return true;
    revalidatingRef.current = true;
    lastRevalidateRef.current = now;
    const capturedSessionGen = sessionGenRef.current;
    try {
      const onboarding = await fetchOnboardingStatus(tok);
      if (sessionGenRef.current !== capturedSessionGen || tokenRef.current !== tok) return false;
      revalidateFailuresRef.current = 0;
      dispatch({ type: "UPDATE_ONBOARDING", sessionGeneration: capturedSessionGen, onboarding });
      const wsId = activeWsRef.current;
      const ws = onboarding.workspaces.find((w) => w.workspace_id === wsId);
      return Boolean(ws && ws.cfo_agent_entitled);
    } catch (err) {
      if (sessionGenRef.current !== capturedSessionGen || tokenRef.current !== tok) return false;
      if (err instanceof ApiError && err.status === 401) {
        abortAllInFlight();
        dispatch({ type: "CLEAR_ALL", sessionExpired: true, error: "Your session has expired. Please sign in again." });
        return false;
      }
      revalidateFailuresRef.current += 1;
      if (revalidateFailuresRef.current >= MAX_CONSECUTIVE_REVALIDATE_FAILURES) {
        // FE-P01: Fail closed when continued authorization cannot be verified beyond tolerance.
        dispatch({
          type: "FAIL_CLOSED_REVALIDATE",
          sessionGeneration: capturedSessionGen,
          error: "Unable to verify continued workspace authorization. Sensitive reports have been cleared.",
        });
      }
      return false;
    } finally {
      revalidatingRef.current = false;
    }
  }, [abortAllInFlight]);

  useEffect(() => {
    if (!state.token) return;
    const onFocus = () => {
      void revalidateOnboarding(false);
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") void revalidateOnboarding(false);
    };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisibility);
    // FE-P01 / FD-3F-04: Periodic 60s revalidation while sensitive financial reports remain visible & tab active.
    const intervalId = window.setInterval(() => {
      if (document.visibilityState === "visible" && (activeUploadRef.current || state.intelligence || state.brief)) {
        void revalidateOnboarding(true);
      }
    }, PERIODIC_REVALIDATE_MS);
    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisibility);
      window.clearInterval(intervalId);
    };
  }, [state.token, state.intelligence, state.brief, revalidateOnboarding]);

  function navigate(next: RouteId) {
    setMobileMenuOpen(false);
    setRoute(next);
    window.location.hash = buildHashRoute(next);
    if (tokenRef.current) {
      void revalidateOnboarding(false);
    }
  }

  async function handleSignIn(e: React.FormEvent) {
    e.preventDefault();
    if (!DEV_TOKEN_AUTH_ENABLED) return;
    const trimmed = tokenInput.trim();
    if (!trimmed) return;
    authAbortRef.current?.abort();
    const ctrl = new AbortController();
    authAbortRef.current = ctrl;
    const reqId = ++authReqSeqRef.current;
    const capturedSessionGen = sessionGenRef.current;

    setAuthBusy(true);
    dispatch({ type: "SET_ERROR", sessionGeneration: capturedSessionGen, error: null });
    try {
      const session = await createOrVerifySession(trimmed, ctrl.signal);
      if (reqId !== authReqSeqRef.current || sessionGenRef.current !== capturedSessionGen) return;
      const onboarding = await fetchOnboardingStatus(trimmed, ctrl.signal);
      if (reqId !== authReqSeqRef.current || sessionGenRef.current !== capturedSessionGen) return;
      dispatch({ type: "SET_AUTH", token: trimmed, session, onboarding });
      lastRevalidateRef.current = Date.now();
      setTokenInput("");
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (reqId !== authReqSeqRef.current || sessionGenRef.current !== capturedSessionGen) return;
      const isUnavailable = err instanceof ApiError && (err.status === 502 || err.status === 503 || err.status === 504);
      dispatch({
        type: "CLEAR_ALL",
        error: err instanceof Error ? err.message : "Authentication failed.",
      });
      if (isUnavailable) {
        dispatch({ type: "SET_ERROR", error: "Authentication service is temporarily unavailable.", serviceUnavailable: true });
      }
    } finally {
      if (reqId === authReqSeqRef.current) setAuthBusy(false);
    }
  }

  async function handleLogout() {
    authReqSeqRef.current += 1;
    metaReqSeqRef.current += 1;
    uploadsReqSeqRef.current += 1;
    reportReqSeqRef.current += 1;
    abortAllInFlight();
    const tok = tokenRef.current;
    dispatch({ type: "CLEAR_ALL" });
    setTokenInput("");
    setWsName("");
    setWsSlug("");
    setRoute("dashboard");
    window.location.hash = buildHashRoute("dashboard");
    if (tok) await logoutSession(tok);
  }

  async function handleCreateWorkspace(e: React.FormEvent) {
    e.preventDefault();
    const tok = tokenRef.current;
    const sess = state.session;
    if (!tok || !sess || !wsName.trim() || !wsSlug.trim()) return;
    wsCreateAbortRef.current?.abort();
    const ctrl = new AbortController();
    wsCreateAbortRef.current = ctrl;
    const capturedSessionGen = sessionGenRef.current;
    setWsBusy(true);
    try {
      await createOnboardingWorkspace(tok, wsName.trim(), wsSlug.trim(), ctrl.signal);
      if (sessionGenRef.current !== capturedSessionGen || tokenRef.current !== tok) return;
      const onboarding = await fetchOnboardingStatus(tok, ctrl.signal);
      if (sessionGenRef.current !== capturedSessionGen || tokenRef.current !== tok) return;
      dispatch({ type: "SET_AUTH", token: tok, session: sess, onboarding });
      setWsName("");
      setWsSlug("");
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (sessionGenRef.current !== capturedSessionGen || tokenRef.current !== tok) return;
      if (err instanceof ApiError && err.status === 401) {
        abortAllInFlight();
        dispatch({ type: "CLEAR_ALL", sessionExpired: true, error: "Your session has expired. Please sign in again." });
        return;
      }
      dispatch({
        type: "SET_ERROR",
        sessionGeneration: capturedSessionGen,
        error: err instanceof Error ? err.message : "Workspace creation failed.",
      });
    } finally {
      if (sessionGenRef.current === capturedSessionGen) setWsBusy(false);
    }
  }

  const handleAuthFailureFromChild = useCallback((err: ApiError, scope: "financial_list") => {
    const kind = classifyAuthFailure(err.status, scope);
    if (kind === "session_expired") {
      abortAllInFlight();
      dispatch({ type: "CLEAR_ALL", sessionExpired: true, error: "Your session has expired. Please sign in again." });
      return;
    }
    if (kind === "access_revoked") {
      dispatch({
        type: "APPLY_UPLOADS_ERROR",
        sessionGeneration: sessionGenRef.current,
        generation: genRef.current,
        requestId: ++uploadsReqSeqRef.current,
        workspaceId: activeWsRef.current ?? "",
        error: err.detail,
        revoked: true,
      });
    }
  }, [abortAllInFlight]);

  const activeWs =
    state.onboarding?.workspaces.find((w) => w.workspace_id === state.activeWorkspaceId) ??
    state.onboarding?.workspaces[0] ??
    null;

  const liveCfoAgent = state.agents.find((a) => a.agent_key === "cfo_agent");
  const isEntitled = Boolean(liveCfoAgent ? liveCfoAgent.entitled : activeWs?.cfo_agent_entitled);
  const canUpload = Boolean(
    activeWs &&
      isEntitled &&
      !state.accessRevoked &&
      (activeWs.role === "owner" || activeWs.role === "admin" || activeWs.role === "analyst"),
  );

  // Independent workspace metadata fetch (FE-F03: must NOT be blocked by financial request failure).
  const fetchMeta = useCallback(() => {
    const tok = tokenRef.current;
    const wsId = activeWsRef.current;
    if (!tok || !wsId) return;
    metaAbortRef.current?.abort();
    const ctrl = new AbortController();
    metaAbortRef.current = ctrl;
    const capturedSessionGen = sessionGenRef.current;
    const capturedGen = genRef.current;
    const reqId = ++metaReqSeqRef.current;

    dispatch({ type: "SET_LOADING_META", loading: true });
    Promise.all([
      fetchWorkspaceMembers(tok, wsId, ctrl.signal),
      fetchWorkspaceAgents(tok, wsId, ctrl.signal),
    ])
      .then(([membersRes, agentsRes]) => {
        dispatch({
          type: "APPLY_META_DATA",
          sessionGeneration: capturedSessionGen,
          generation: capturedGen,
          requestId: reqId,
          workspaceId: wsId,
          members: membersRes.items,
          membersTotal: membersRes.total,
          agents: agentsRes.items,
        });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (sessionGenRef.current !== capturedSessionGen || tokenRef.current !== tok) return;
        if (err instanceof ApiError) {
          const kind = classifyAuthFailure(err.status, "workspace_meta");
          if (kind === "session_expired") {
            abortAllInFlight();
            dispatch({ type: "CLEAR_ALL", sessionExpired: true, error: "Your session has expired. Please sign in again." });
            return;
          }
          dispatch({
            type: "APPLY_META_ERROR",
            sessionGeneration: capturedSessionGen,
            generation: capturedGen,
            requestId: reqId,
            workspaceId: wsId,
            error: err.detail,
            revoked: kind === "access_revoked",
            serviceUnavailable: kind === "service_unavailable",
          });
          return;
        }
        dispatch({
          type: "APPLY_META_ERROR",
          sessionGeneration: capturedSessionGen,
          generation: capturedGen,
          requestId: reqId,
          workspaceId: wsId,
          error: err instanceof Error ? err.message : "Failed to load workspace metadata.",
        });
      });
  }, [abortAllInFlight]);

  // Independent financial upload list fetch (FE-F03: skip when workspace lacks entitlement).
  const fetchUploadsPage = useCallback((offset: number) => {
    const tok = tokenRef.current;
    const wsId = activeWsRef.current;
    if (!tok || !wsId) return;
    uploadsAbortRef.current?.abort();
    const ctrl = new AbortController();
    uploadsAbortRef.current = ctrl;
    const capturedSessionGen = sessionGenRef.current;
    const capturedGen = genRef.current;
    const reqId = ++uploadsReqSeqRef.current;

    dispatch({ type: "SET_LOADING_UPLOADS", loading: true });
    fetchUploads(tok, wsId, { limit: UPLOADS_PAGE_SIZE, offset, signal: ctrl.signal })
      .then((res) => {
        dispatch({
          type: "APPLY_UPLOADS_DATA",
          sessionGeneration: capturedSessionGen,
          generation: capturedGen,
          requestId: reqId,
          workspaceId: wsId,
          uploads: res.uploads,
          total: res.total,
          offset,
        });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (sessionGenRef.current !== capturedSessionGen || tokenRef.current !== tok) return;
        if (err instanceof ApiError) {
          const kind = classifyAuthFailure(err.status, "financial_list");
          if (kind === "session_expired") {
            abortAllInFlight();
            dispatch({ type: "CLEAR_ALL", sessionExpired: true, error: "Your session has expired. Please sign in again." });
            return;
          }
          dispatch({
            type: "APPLY_UPLOADS_ERROR",
            sessionGeneration: capturedSessionGen,
            generation: capturedGen,
            requestId: reqId,
            workspaceId: wsId,
            error: err.detail,
            revoked: kind === "access_revoked",
            serviceUnavailable: kind === "service_unavailable",
          });
          return;
        }
        dispatch({
          type: "APPLY_UPLOADS_ERROR",
          sessionGeneration: capturedSessionGen,
          generation: capturedGen,
          requestId: reqId,
          workspaceId: wsId,
          error: err instanceof Error ? err.message : "Failed to load uploads.",
        });
      });
  }, [abortAllInFlight]);

  useEffect(() => {
    if (!state.token || !state.activeWorkspaceId) return;
    fetchMeta();
    return () => metaAbortRef.current?.abort();
  }, [state.token, state.activeWorkspaceId, fetchMeta]);

  useEffect(() => {
    if (!state.token || !state.activeWorkspaceId || !isEntitled || state.accessRevoked) return;
    fetchUploadsPage(state.uploadsOffset);
    return () => uploadsAbortRef.current?.abort();
  }, [state.token, state.activeWorkspaceId, isEntitled, state.accessRevoked, state.uploadsOffset, fetchUploadsPage]);

  useEffect(() => {
    if (!state.token || !state.activeWorkspaceId || !state.activeUploadId || !isEntitled || state.accessRevoked) return;
    reportAbortRef.current?.abort();
    const ctrl = new AbortController();
    reportAbortRef.current = ctrl;
    const capturedSessionGen = sessionGenRef.current;
    const capturedGen = genRef.current;
    const wsId = state.activeWorkspaceId;
    const upId = state.activeUploadId;
    const tok = state.token;
    const reqId = ++reportReqSeqRef.current;

    dispatch({ type: "SET_LOADING_REPORT", loading: true });
    Promise.all([
      fetchCfoIntelligence(tok, wsId, upId, ctrl.signal),
      fetchBusinessBrief(tok, wsId, upId, ctrl.signal),
    ])
      .then(([intelligence, brief]) => {
        dispatch({
          type: "APPLY_REPORT_DATA",
          sessionGeneration: capturedSessionGen,
          generation: capturedGen,
          requestId: reqId,
          workspaceId: wsId,
          uploadId: upId,
          intelligence,
          brief,
        });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (sessionGenRef.current !== capturedSessionGen || tokenRef.current !== tok) return;
        if (err instanceof ApiError) {
          const kind = classifyAuthFailure(err.status, "financial_report");
          if (kind === "session_expired") {
            abortAllInFlight();
            dispatch({ type: "CLEAR_ALL", sessionExpired: true, error: "Your session has expired. Please sign in again." });
            return;
          }
          dispatch({
            type: "APPLY_REPORT_ERROR",
            sessionGeneration: capturedSessionGen,
            generation: capturedGen,
            requestId: reqId,
            workspaceId: wsId,
            uploadId: upId,
            error: err.detail,
            revoked: kind === "access_revoked",
            missingUpload: kind === "missing_resource",
            serviceUnavailable: kind === "service_unavailable",
          });
          return;
        }
        dispatch({
          type: "APPLY_REPORT_ERROR",
          sessionGeneration: capturedSessionGen,
          generation: capturedGen,
          requestId: reqId,
          workspaceId: wsId,
          uploadId: upId,
          error: err instanceof Error ? err.message : "Failed to load CFO report.",
        });
      });
    return () => reportAbortRef.current?.abort();
  }, [state.token, state.activeWorkspaceId, state.activeUploadId, state.generation, isEntitled, state.accessRevoked, abortAllInFlight]);

  const customerState = deriveCustomerState(state);

  // 1. Unauthenticated / Session Expired View
  if (!state.token || !state.session || !state.onboarding) {
    return (
      <main className="auth-shell">
        <div className="auth-card">
          <img className="auth-logo" src="/mitracfo-logo-stacked.png" alt="MitraCFO — From Books to Boardroom." />
          <p className="eyebrow">INTELLIGENT AGENTS. SMARTER BUSINESS.</p>
          <h1>CFO financial intelligence built for clarity.</h1>
          {state.error && <div className="banner banner--high" role="alert">{state.error}</div>}
          {DEV_TOKEN_AUTH_ENABLED ? (
            <>
              <p className="card-sub">
                Development / pilot session login. Tokens and financial payloads remain strictly in memory and are cleared on sign-out or reload.
                Live Supabase customer authentication remains a mandatory production gate.
              </p>
              <form onSubmit={handleSignIn} className="auth-form">
                <label className="field-label" htmlFor="jwt-input">Bearer Session Token (Dev / Pilot Only)</label>
                <input
                  id="jwt-input"
                  type="password"
                  autoComplete="off"
                  placeholder="Paste verified JWT session token"
                  value={tokenInput}
                  onChange={(e) => setTokenInput(e.target.value)}
                />
                <button type="submit" className="btn btn--primary" disabled={authBusy || !tokenInput.trim()}>
                  {authBusy ? "Verifying Session\u2026" : "Sign In to CFO Workspace"}
                </button>
              </form>
            </>
          ) : (
            <div className="banner banner--info" role="status">
              Customer sign-in is disabled in this production build until live Supabase Authentication is enabled.
              Developer token login is restricted to approved development/test builds.
            </div>
          )}
        </div>
      </main>
    );
  }

  // 2. Onboarding: No workspace yet
  if (customerState === "workspace_required" || !activeWs) {
    return (
      <main className="auth-shell">
        <div className="auth-card">
          <img className="auth-logo" src="/mitracfo-logo-stacked.png" alt="MitraCFO — From Books to Boardroom." />
          <p className="eyebrow">ONBOARDING</p>
          <h1>Create your business workspace</h1>
          <p className="card-sub">Signed in as {state.session.user.email}</p>
          {state.error && <div className="banner banner--high" role="alert">{state.error}</div>}
          <form onSubmit={handleCreateWorkspace} className="auth-form">
            <label className="field-label" htmlFor="ws-name">Workspace Name</label>
            <input id="ws-name" value={wsName} onChange={(e) => setWsName(e.target.value)} placeholder="Acme Trading Pvt. Ltd." />
            <label className="field-label" htmlFor="ws-slug">Workspace Slug</label>
            <input id="ws-slug" value={wsSlug} onChange={(e) => setWsSlug(e.target.value)} placeholder="acme-trading" />
            <button type="submit" className="btn btn--primary" disabled={wsBusy}>
              {wsBusy ? "Creating\u2026" : "Create Workspace"}
            </button>
            <button type="button" className="btn btn--secondary" onClick={handleLogout}>Sign Out</button>
          </form>
        </div>
      </main>
    );
  }

  const uploadContextKey = buildUploadContextKey(
    state.session.session.session_id,
    activeWs.workspace_id,
    activeWs.role,
    isEntitled && !state.accessRevoked,
  );
  const needsReport = ["dashboard", "receivables", "payables", "liquidity", "risks", "brief"].includes(route);
  const isLoading = state.loadingMeta || state.loadingUploads || state.loadingReport;
  const activeBannerError = state.error ?? state.reportError ?? state.uploadsError ?? state.metaError;

  return (
    <div className="app-layout">
      <aside
        id="primary-sidebar-nav"
        className={`sidebar no-print ${mobileMenuOpen ? "sidebar--open" : ""}`}
        aria-label="Primary navigation"
      >
        <div className="sidebar-brand">
          <img src="/mitracfo-logo-sidebar.jpg" alt="MitraCFO" className="sidebar-logo" />
          <div>
            <p className="eyebrow">SANMITRA</p>
            <strong>OfficeMitra</strong>
          </div>
        </div>
        <nav className="sidebar-nav">
          {NAV_GROUPS.map((grp) => (
            <div key={grp.group} className="nav-group">
              <p className="nav-group-label">{grp.group}</p>
              {grp.items.map((item) => {
                if (item.id === "upload" && !canUpload) return null;
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={`nav-item ${route === item.id ? "nav-item--active" : ""}`}
                    onClick={() => navigate(item.id)}
                    aria-current={route === item.id ? "page" : undefined}
                  >
                    {item.label}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="sidebar-footer">
          <p className="caption">Advisory only (A1–A3) &middot; Human A4 approval</p>
          <button type="button" className="btn btn--secondary btn--sm" onClick={handleLogout}>
            Sign Out
          </button>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar no-print">
          <button
            ref={mobileMenuBtnRef}
            type="button"
            className="btn btn--secondary btn--sm mobile-menu-btn"
            onClick={() => setMobileMenuOpen((v) => !v)}
            aria-label="Toggle navigation menu"
            aria-expanded={mobileMenuOpen}
            aria-controls="primary-sidebar-nav"
          >
            Menu
          </button>
          <div className="topbar-context">
            <label htmlFor="ws-select" className="sr-only">Active Workspace</label>
            <select
              id="ws-select"
              value={activeWs.workspace_id}
              onChange={(e) => {
                metaAbortRef.current?.abort();
                uploadsAbortRef.current?.abort();
                reportAbortRef.current?.abort();
                dispatch({ type: "SELECT_WORKSPACE", workspaceId: e.target.value });
              }}
            >
              {state.onboarding.workspaces.map((w) => (
                <option key={w.workspace_id} value={w.workspace_id}>
                  {w.name} ({w.role})
                </option>
              ))}
            </select>
            {state.intelligence && (
              <span className="context-pill">
                v{state.intelligence.lineage.upload_version} &middot; {state.intelligence.lineage.as_of_date}
              </span>
            )}
          </div>
          <span className="caption">{state.session.user.email}</span>
        </header>

        <main className="content">
          {customerState === "pending_entitlement" && (
            <div className="banner banner--warning" role="status">
              Activation pending: This workspace does not currently have an active CFO Agent entitlement. Contact SanMitra support to activate pilot access.
            </div>
          )}
          {customerState === "access_revoked" && (
            <div className="banner banner--high" role="alert">
              Access revoked: Financial reports and uploads are no longer accessible for this workspace.
            </div>
          )}
          {activeBannerError && customerState !== "access_revoked" && (
            <div className="banner banner--high" role="alert">{activeBannerError}</div>
          )}
          {isLoading && <p className="caption" role="status">Loading authoritative financial data&hellip;</p>}

          {route === "upload" && (
            <UploadWizard
              key={uploadContextKey}
              contextKey={uploadContextKey}
              token={state.token}
              workspaceId={activeWs.workspace_id}
              workspaceName={activeWs.name}
              role={activeWs.role}
              entitled={isEntitled && !state.accessRevoked}
              onUploaded={(expectedCtx) => {
                if (expectedCtx === uploadContextKey) fetchUploadsPage(0);
              }}
              onOpenReport={(uploadId, expectedCtx) => {
                if (expectedCtx !== uploadContextKey) return;
                dispatch({ type: "SELECT_UPLOAD", uploadId });
                navigate("dashboard");
              }}
              onAuthFailure={handleAuthFailureFromChild}
            />
          )}

          {route === "history" && (
            <SnapshotHistory
              uploads={state.uploads}
              total={state.uploadsTotal}
              offset={state.uploadsOffset}
              pageSize={UPLOADS_PAGE_SIZE}
              activeUploadId={state.activeUploadId}
              onSelect={(uploadId) => {
                dispatch({ type: "SELECT_UPLOAD", uploadId });
                navigate("dashboard");
              }}
              onPageChange={(nextOffset) => dispatch({ type: "SET_UPLOADS_OFFSET", offset: nextOffset })}
            />
          )}

          {route === "settings" && (
            <SettingsView
              email={state.session.user.email}
              role={activeWs.role}
              workspaceName={activeWs.name}
              members={state.members}
              membersTotal={state.membersTotal}
              agents={state.agents}
              onLogout={handleLogout}
            />
          )}

          {needsReport && !state.intelligence && !isLoading && (
            <div className="card">
              <h2 className="page-title">
                {isEntitled && !state.accessRevoked ? "No Accepted Snapshot Selected" : "CFO Reports Unavailable"}
              </h2>
              <p className="card-sub">
                {isEntitled && !state.accessRevoked
                  ? "Upload a valid values-only INR .xlsx workbook or select an accepted snapshot from Snapshot History to view CFO intelligence and Business Brief."
                  : "An active CFO Agent entitlement is required to view financial intelligence and Business Briefs for this workspace."}
              </p>
              {isEntitled && !state.accessRevoked && (
                <div className="btn-row">
                  {canUpload && (
                    <button type="button" className="btn btn--primary" onClick={() => navigate("upload")}>
                      Upload Workbook
                    </button>
                  )}
                  <button type="button" className="btn btn--secondary" onClick={() => navigate("history")}>
                    View Snapshot History
                  </button>
                </div>
              )}
            </div>
          )}

          {route === "dashboard" && state.intelligence && (
            <ExecutiveDashboard intel={state.intelligence} canUpload={canUpload} onNavigate={navigate} />
          )}
          {route === "diagnostics-accounting" && (
            <DiagnosticsAccountingView
              token={state.token}
              workspaceId={activeWs.workspace_id}
              workspaceName={activeWs.name}
            />
          )}
          {route === "receivables" && state.intelligence && (
            <SideIntelligenceView side={state.intelligence.receivables} heading="Receivables Intelligence" entityLabel="Customer" />
          )}
          {route === "payables" && state.intelligence && (
            <SideIntelligenceView side={state.intelligence.payables} heading="Payables Intelligence" entityLabel="Supplier" />
          )}
          {route === "liquidity" && state.intelligence && <LiquidityView intel={state.intelligence} />}
          {route === "treasury" && state.activeUploadId && (
            <TreasuryWcView
              token={state.token}
              workspaceId={activeWs.workspace_id}
              uploadId={state.activeUploadId}
            />
          )}
          {route === "planning" && (
            <PlanningKpiView token={state.token} workspaceId={activeWs.workspace_id} />
          )}
          {route === "cost-strategy" && (
            <CostStrategyView token={state.token} workspaceId={activeWs.workspace_id} />
          )}
          {route === "capex-finance" && (
            <CapexCorpFinView token={state.token} workspaceId={activeWs.workspace_id} />
          )}
          {route === "risk-growth" && (
            <RiskGrowthView token={state.token} workspaceId={activeWs.workspace_id} />
          )}
          {route === "risks" && state.intelligence && <RisksView intel={state.intelligence} />}
          {route === "actions" && (
            <ActionsView
              token={state.token}
              workspaceId={activeWs.workspace_id}
              activeUploadId={state.activeUploadId}
              currentUserId={state.session.user.id}
              canEdit={canUpload}
            />
          )}
          {route === "brief" && state.brief && (
            <BriefView
              brief={state.brief}
              onBeforeExport={async () => {
                const capturedGen = genRef.current;
                const capturedUp = activeUploadRef.current;
                const ok = await revalidateOnboarding(true);
                return ok && genRef.current === capturedGen && activeUploadRef.current === capturedUp;
              }}
            />
          )}
          {route === "board-pack" && state.activeUploadId && (
            <BoardPackView
              token={state.token}
              workspaceId={activeWs.workspace_id}
              uploadId={state.activeUploadId}
            />
          )}
          {route === "compliance" && (
            <ComplianceView
              token={state.token}
              workspaceId={activeWs.workspace_id}
              canEdit={canUpload}
            />
          )}
          {route === "transform-partnering" && (
            <TransformPartnerView token={state.token} workspaceId={activeWs.workspace_id} />
          )}
        </main>
      </div>
    </div>
  );
}
