/**
 * Memory-only application state reducer with layered generation guards (FE-04, FE-05, FE-F01, FE-F02, FE-F03).
 * Stale success OR error callbacks from prior sessions, workspaces, snapshots, or concurrent requests are unconditionally discarded.
 */

import type {
  BusinessBriefResponse,
  CfoIntelligence,
  CustomerAccessState,
  FinancialUploadSummary,
  OnboardingStatus,
  SessionInfo,
  WorkspaceAgentStatus,
  WorkspaceMember,
} from "../types";

export const UPLOADS_PAGE_SIZE = 25;

export interface AppState {
  token: string | null;
  session: SessionInfo | null;
  onboarding: OnboardingStatus | null;
  activeWorkspaceId: string | null;
  activeUploadId: string | null;
  sessionGeneration: number;
  generation: number;
  uploadsRequestId: number;
  metaRequestId: number;
  reportRequestId: number;
  uploads: FinancialUploadSummary[];
  uploadsTotal: number;
  uploadsOffset: number;
  intelligence: CfoIntelligence | null;
  brief: BusinessBriefResponse | null;
  members: WorkspaceMember[];
  membersTotal: number;
  agents: WorkspaceAgentStatus[];
  loadingMeta: boolean;
  loadingUploads: boolean;
  loadingReport: boolean;
  accessRevoked: boolean;
  sessionExpired: boolean;
  serviceUnavailable: boolean;
  error: string | null;
  metaError: string | null;
  uploadsError: string | null;
  reportError: string | null;
}

export const INITIAL_STATE: AppState = {
  token: null,
  session: null,
  onboarding: null,
  activeWorkspaceId: null,
  activeUploadId: null,
  sessionGeneration: 0,
  generation: 0,
  uploadsRequestId: 0,
  metaRequestId: 0,
  reportRequestId: 0,
  uploads: [],
  uploadsTotal: 0,
  uploadsOffset: 0,
  intelligence: null,
  brief: null,
  members: [],
  membersTotal: 0,
  agents: [],
  loadingMeta: false,
  loadingUploads: false,
  loadingReport: false,
  accessRevoked: false,
  sessionExpired: false,
  serviceUnavailable: false,
  error: null,
  metaError: null,
  uploadsError: null,
  reportError: null,
};

export type AppAction =
  | { type: "CLEAR_ALL"; error?: string | null; sessionExpired?: boolean }
  | { type: "SET_AUTH"; token: string; session: SessionInfo; onboarding: OnboardingStatus }
  | { type: "UPDATE_ONBOARDING"; sessionGeneration: number; onboarding: OnboardingStatus }
  | { type: "SELECT_WORKSPACE"; workspaceId: string | null }
  | { type: "SELECT_UPLOAD"; uploadId: string | null }
  | { type: "SET_UPLOADS_OFFSET"; offset: number }
  | { type: "SET_LOADING_META"; loading: boolean }
  | { type: "SET_LOADING_UPLOADS"; loading: boolean }
  | { type: "SET_LOADING_REPORT"; loading: boolean }
  | { type: "SET_ERROR"; sessionGeneration?: number; error: string | null; serviceUnavailable?: boolean }
  | {
      type: "APPLY_META_DATA";
      sessionGeneration: number;
      generation: number;
      requestId: number;
      workspaceId: string;
      members: WorkspaceMember[];
      membersTotal: number;
      agents: WorkspaceAgentStatus[];
    }
  | {
      type: "APPLY_META_ERROR";
      sessionGeneration: number;
      generation: number;
      requestId: number;
      workspaceId: string;
      error: string;
      revoked?: boolean;
      serviceUnavailable?: boolean;
    }
  | {
      type: "APPLY_UPLOADS_DATA";
      sessionGeneration: number;
      generation: number;
      requestId: number;
      workspaceId: string;
      uploads: FinancialUploadSummary[];
      total: number;
      offset: number;
    }
  | {
      type: "APPLY_UPLOADS_ERROR";
      sessionGeneration: number;
      generation: number;
      requestId: number;
      workspaceId: string;
      error: string;
      revoked?: boolean;
      serviceUnavailable?: boolean;
    }
  | {
      type: "APPLY_REPORT_DATA";
      sessionGeneration: number;
      generation: number;
      requestId: number;
      workspaceId: string;
      uploadId: string;
      intelligence: CfoIntelligence;
      brief: BusinessBriefResponse;
    }
  | {
      type: "APPLY_REPORT_ERROR";
      sessionGeneration: number;
      generation: number;
      requestId: number;
      workspaceId: string;
      uploadId: string;
      error: string;
      revoked?: boolean;
      missingUpload?: boolean;
      serviceUnavailable?: boolean;
    }
  | {
      type: "FAIL_CLOSED_REVALIDATE";
      sessionGeneration: number;
      error: string;
    };

export function classifyAuthFailure(
  status: number,
  scope: "session" | "workspace_meta" | "financial_list" | "financial_report",
): "session_expired" | "access_revoked" | "missing_resource" | "service_unavailable" | "other" {
  if (status === 401) return "session_expired";
  if (status === 403) return "access_revoked";
  if (status === 404) {
    if (scope === "financial_report") return "missing_resource";
    return "access_revoked";
  }
  if (status === 502 || status === 503 || status === 504) return "service_unavailable";
  return "other";
}

export function deriveCustomerState(state: AppState): CustomerAccessState {
  if (state.sessionExpired) return "session_expired";
  if (!state.token || !state.session || !state.onboarding) return "unauthenticated";
  if (state.serviceUnavailable && !state.intelligence && state.onboarding.workspaces.length === 0) {
    return "service_unavailable";
  }
  if (state.onboarding.workspaces.length === 0) return "workspace_required";
  if (state.accessRevoked) return "access_revoked";
  const activeWs =
    state.onboarding.workspaces.find((w) => w.workspace_id === state.activeWorkspaceId) ??
    state.onboarding.workspaces[0];
  const liveAgent = state.agents.find((a) => a.agent_key === "cfo_agent");
  const entitled = liveAgent ? liveAgent.entitled : activeWs.cfo_agent_entitled;
  if (!entitled) return "pending_entitlement";
  if (state.serviceUnavailable) return "service_unavailable";
  return "entitled_ready";
}

export function buildUploadContextKey(
  sessionId: string | null,
  workspaceId: string | null,
  role: string | null,
  entitled: boolean,
): string {
  return `${sessionId ?? "anon"}:${workspaceId ?? "none"}:${role ?? "none"}:${entitled ? "1" : "0"}`;
}

export function appReducer(state: AppState, action: AppAction): AppState {
  switch (action.type) {
    case "CLEAR_ALL":
      return {
        ...INITIAL_STATE,
        sessionGeneration: state.sessionGeneration + 1,
        generation: state.generation + 1,
        sessionExpired: Boolean(action.sessionExpired),
        error: action.error ?? null,
      };
    case "SET_AUTH": {
      const firstWs = action.onboarding.workspaces[0]?.workspace_id ?? null;
      return {
        ...INITIAL_STATE,
        token: action.token,
        session: action.session,
        onboarding: action.onboarding,
        activeWorkspaceId: firstWs,
        sessionGeneration: state.sessionGeneration + 1,
        generation: state.generation + 1,
      };
    }
    case "UPDATE_ONBOARDING": {
      if (action.sessionGeneration !== state.sessionGeneration) return state;
      const wsList = action.onboarding.workspaces;
      const stillPresent = wsList.find((w) => w.workspace_id === state.activeWorkspaceId);
      if (state.activeWorkspaceId && !stillPresent) {
        // Active workspace was revoked or archived remotely: clear all financial state immediately.
        const nextWs = wsList[0]?.workspace_id ?? null;
        return {
          ...state,
          onboarding: action.onboarding,
          activeWorkspaceId: nextWs,
          activeUploadId: null,
          uploads: [],
          uploadsTotal: 0,
          uploadsOffset: 0,
          intelligence: null,
          brief: null,
          members: [],
          membersTotal: 0,
          agents: [],
          accessRevoked: wsList.length === 0 ? false : true,
          error: "Your access to the previously selected workspace is no longer available.",
          generation: state.generation + 1,
        };
      }
      if (stillPresent && !stillPresent.cfo_agent_entitled && (state.intelligence || state.brief || state.uploads.length > 0)) {
        return {
          ...state,
          onboarding: action.onboarding,
          activeUploadId: null,
          uploads: [],
          uploadsTotal: 0,
          intelligence: null,
          brief: null,
          accessRevoked: true,
          error: "CFO Agent entitlement is no longer active for this workspace.",
          generation: state.generation + 1,
        };
      }
      return {
        ...state,
        onboarding: action.onboarding,
        activeWorkspaceId: state.activeWorkspaceId ?? wsList[0]?.workspace_id ?? null,
      };
    }
    case "SELECT_WORKSPACE":
      return {
        ...state,
        activeWorkspaceId: action.workspaceId,
        activeUploadId: null,
        uploads: [],
        uploadsTotal: 0,
        uploadsOffset: 0,
        intelligence: null,
        brief: null,
        members: [],
        membersTotal: 0,
        agents: [],
        accessRevoked: false,
        serviceUnavailable: false,
        error: null,
        metaError: null,
        uploadsError: null,
        reportError: null,
        generation: state.generation + 1,
      };
    case "SELECT_UPLOAD":
      return {
        ...state,
        activeUploadId: action.uploadId,
        intelligence: null,
        brief: null,
        reportError: null,
        error: null,
        generation: state.generation + 1,
      };
    case "SET_UPLOADS_OFFSET":
      return {
        ...state,
        uploadsOffset: Math.max(0, action.offset),
        uploadsRequestId: state.uploadsRequestId + 1,
      };
    case "SET_LOADING_META":
      return { ...state, loadingMeta: action.loading };
    case "SET_LOADING_UPLOADS":
      return { ...state, loadingUploads: action.loading };
    case "SET_LOADING_REPORT":
      return { ...state, loadingReport: action.loading };
    case "SET_ERROR":
      if (action.sessionGeneration !== undefined && action.sessionGeneration !== state.sessionGeneration) {
        return state;
      }
      return {
        ...state,
        error: action.error,
        serviceUnavailable: Boolean(action.serviceUnavailable),
      };
    case "APPLY_META_DATA": {
      if (
        action.sessionGeneration !== state.sessionGeneration ||
        action.generation !== state.generation ||
        action.requestId < state.metaRequestId ||
        action.workspaceId !== state.activeWorkspaceId
      ) {
        return state;
      }
      const cfo = action.agents.find((a) => a.agent_key === "cfo_agent");
      const hadFinancialData = Boolean(state.intelligence || state.brief || state.uploads.length > 0);
      const isRevokedOrExpired =
        Boolean(cfo && !cfo.entitled) &&
        (cfo?.entitlement_status === "revoked" ||
          cfo?.entitlement_status === "suspended" ||
          cfo?.entitlement_status === "expired" ||
          hadFinancialData);
      return {
        ...state,
        metaRequestId: action.requestId,
        members: action.members,
        membersTotal: action.membersTotal,
        agents: action.agents,
        loadingMeta: false,
        metaError: null,
        ...(isRevokedOrExpired
          ? {
              uploads: [],
              uploadsTotal: 0,
              activeUploadId: null,
              intelligence: null,
              brief: null,
              accessRevoked: true,
              error: "CFO Agent entitlement is no longer active for this workspace.",
            }
          : {}),
      };
    }
    case "APPLY_META_ERROR": {
      if (
        action.sessionGeneration !== state.sessionGeneration ||
        action.generation !== state.generation ||
        action.requestId < state.metaRequestId ||
        action.workspaceId !== state.activeWorkspaceId
      ) {
        return state;
      }
      return {
        ...state,
        metaRequestId: action.requestId,
        loadingMeta: false,
        metaError: action.error,
        serviceUnavailable: Boolean(action.serviceUnavailable),
        ...(action.revoked
          ? {
              accessRevoked: true,
              uploads: [],
              uploadsTotal: 0,
              activeUploadId: null,
              intelligence: null,
              brief: null,
              members: [],
              membersTotal: 0,
              agents: [],
              error: action.error,
            }
          : {}),
      };
    }
    case "APPLY_UPLOADS_DATA": {
      if (
        action.sessionGeneration !== state.sessionGeneration ||
        action.generation !== state.generation ||
        action.requestId < state.uploadsRequestId ||
        action.workspaceId !== state.activeWorkspaceId
      ) {
        return state;
      }
      const eligible = action.uploads.find((u) => u.status === "accepted" && u.report_eligible);
      const keepActive = state.activeUploadId;
      return {
        ...state,
        uploadsRequestId: action.requestId,
        uploads: action.uploads,
        uploadsTotal: action.total,
        uploadsOffset: action.offset,
        activeUploadId: keepActive ?? (action.offset === 0 ? (eligible?.upload_id ?? null) : null),
        loadingUploads: false,
        uploadsError: null,
        accessRevoked: false,
      };
    }
    case "APPLY_UPLOADS_ERROR": {
      if (
        action.sessionGeneration !== state.sessionGeneration ||
        action.generation !== state.generation ||
        action.requestId < state.uploadsRequestId ||
        action.workspaceId !== state.activeWorkspaceId
      ) {
        return state;
      }
      return {
        ...state,
        uploadsRequestId: action.requestId,
        loadingUploads: false,
        uploadsError: action.error,
        serviceUnavailable: Boolean(action.serviceUnavailable),
        ...(action.revoked
          ? {
              accessRevoked: true,
              uploads: [],
              uploadsTotal: 0,
              activeUploadId: null,
              intelligence: null,
              brief: null,
              error: action.error,
            }
          : {}),
      };
    }
    case "APPLY_REPORT_DATA": {
      if (
        action.sessionGeneration !== state.sessionGeneration ||
        action.generation !== state.generation ||
        action.requestId < state.reportRequestId ||
        action.workspaceId !== state.activeWorkspaceId ||
        action.uploadId !== state.activeUploadId
      ) {
        return state;
      }
      return {
        ...state,
        reportRequestId: action.requestId,
        intelligence: action.intelligence,
        brief: action.brief,
        loadingReport: false,
        reportError: null,
        accessRevoked: false,
      };
    }
    case "APPLY_REPORT_ERROR": {
      if (
        action.sessionGeneration !== state.sessionGeneration ||
        action.generation !== state.generation ||
        action.requestId < state.reportRequestId ||
        action.workspaceId !== state.activeWorkspaceId ||
        action.uploadId !== state.activeUploadId
      ) {
        return state;
      }
      return {
        ...state,
        reportRequestId: action.requestId,
        loadingReport: false,
        reportError: action.error,
        serviceUnavailable: Boolean(action.serviceUnavailable),
        ...(action.revoked
          ? {
              accessRevoked: true,
              activeUploadId: null,
              intelligence: null,
              brief: null,
              uploads: [],
              uploadsTotal: 0,
              error: action.error,
            }
          : action.missingUpload
            ? {
                activeUploadId: null,
                intelligence: null,
                brief: null,
                error: action.error,
              }
            : {}),
      };
    }
    case "FAIL_CLOSED_REVALIDATE": {
      if (action.sessionGeneration !== state.sessionGeneration) return state;
      return {
        ...state,
        loadingReport: false,
        accessRevoked: true,
        serviceUnavailable: true,
        activeUploadId: null,
        intelligence: null,
        brief: null,
        uploads: [],
        uploadsTotal: 0,
        reportError: action.error,
        error: action.error,
        generation: state.generation + 1,
      };
    }
  }
}
