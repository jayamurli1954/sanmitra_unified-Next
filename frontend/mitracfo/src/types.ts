/** Exact TypeScript contracts matching SanMitra AgentCloud backend Pydantic schemas (FE-F05). */

export type WorkspaceRole = "owner" | "admin" | "analyst" | "viewer";

export type RouteId =
  | "dashboard"
  | "diagnostics-accounting"
  | "upload"
  | "history"
  | "receivables"
  | "payables"
  | "liquidity"
  | "treasury"
  | "planning"
  | "cost-strategy"
  | "capex-finance"
  | "risk-growth"
  | "risks"
  | "actions"
  | "brief"
  | "board-pack"
  | "compliance"
  | "transform-partnering"
  | "settings";

export type CustomerAccessState =
  | "unauthenticated"
  | "workspace_required"
  | "pending_entitlement"
  | "entitled_ready"
  | "access_revoked"
  | "session_expired"
  | "service_unavailable";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string | null;
  status: string;
  email_verified: boolean;
}

export interface AuthSessionDetails {
  session_id: string;
  provider_session_id: string;
  status: string;
  authenticated_at: string;
  expires_at: string;
}

/** Matches backend AuthSessionEstablishmentResponse (POST /api/v1/auth/session). */
export interface SessionInfo {
  user: AuthUser;
  session: AuthSessionDetails;
}

/** Matches backend OnboardingAgentSummary. */
export interface OnboardingAgentSummary {
  agent_key: string;
  display_name: string;
  catalogue_status: string;
  entitled: boolean;
  entitlement_status: string | null;
  execution_permitted: boolean;
  execution_engine_available: boolean;
  can_execute: boolean;
}

/** Matches backend OnboardingWorkspaceSummary. */
export interface OnboardingWorkspaceSummary {
  id: string;
  name: string;
  slug: string;
  country_code: string;
  base_currency: string;
  timezone: string;
  locale: string;
  fy_start_month: number;
  my_role: WorkspaceRole;
  created_at: string;
  agents: OnboardingAgentSummary[];
}

/** Derived convenience view of an onboarding workspace for the UI. */
export interface OnboardingWorkspaceItem extends OnboardingWorkspaceSummary {
  workspace_id: string;
  role: WorkspaceRole;
  cfo_agent_entitled: boolean;
  cfo_execution_engine_available: boolean;
}

/** Matches backend OnboardingStatusResponse (GET /api/v1/onboarding/status). */
export interface OnboardingStatus {
  stage: "workspace_required" | "pending_entitlement" | "ready_for_agent_setup";
  has_active_workspace: boolean;
  has_entitled_agent: boolean;
  onboarding_complete: boolean;
  cfo_execution_engine_available: boolean;
  workspaces: OnboardingWorkspaceItem[];
}

export interface ValidationIssue {
  severity: "error" | "warning";
  code: string;
  message: string;
  source_sheet: string | null;
  source_row: number | null;
  field_name: string | null;
}

export interface FinancialUploadSummary {
  upload_id: string;
  workspace_id: string;
  version_number: number;
  content_sha256: string;
  sanitized_filename: string;
  contract_version: string;
  parser_version: string;
  status: "accepted" | "rejected";
  report_eligible: boolean;
  is_duplicate: boolean;
  raw_file_retained: boolean;
  company_id: string | null;
  company_name: string | null;
  as_of_date: string | null;
  financial_year_start: string | null;
  currency: string | null;
  cash_and_bank: string | null;
  income_fytd: string | null;
  expense_fytd: string | null;
  gst_payable: string | null;
  gst_registration_type: string | null;
  ar_control_total: string | null;
  ap_control_total: string | null;
  ar_detail_total: string;
  ap_detail_total: string;
  ar_reconciliation_status: string;
  ap_reconciliation_status: string;
  ar_item_count: number;
  ap_item_count: number;
  ar_due_date_unknown_count: number;
  ar_due_date_unknown_total: string;
  ap_due_date_unknown_count: number;
  ap_due_date_unknown_total: string;
  uploaded_by_user_id: string;
  created_at: string;
  ingestion_engine_available: boolean;
  cfo_execution_engine_available: boolean;
  issues: ValidationIssue[];
}

export interface FinancialUploadListResponse {
  uploads: FinancialUploadSummary[];
  total: number;
}

export interface AgingBucket {
  label: string;
  count: number;
  total: string;
}

export interface SideIntelligence {
  total_outstanding: string;
  item_count: number;
  confirmed_overdue: { count: number; total: string; share_pct: string | null };
  due_today: { count: number; total: string };
  not_yet_due: { count: number; total: string };
  due_date_unknown: { count: number; total: string; share_pct: string | null };
  aging_buckets: {
    "1_30": AgingBucket;
    "31_60": AgingBucket;
    "61_90": AgingBucket;
    "91_plus": AgingBucket;
  };
  upcoming_horizons: Record<
    "7d" | "14d" | "30d",
    { horizon_days: number; count: number; total: string; definition: string }
  >;
  concentration: {
    basis: string;
    disclosure: string;
    party_count: number;
    top_1_share_pct: string | null;
    top_3_share_pct: string | null;
    top_5_share_pct: string | null;
    top_parties: Array<{ party: string; amount: string; share_pct: string | null }>;
  };
  top_overdue: Array<{
    party: string;
    bill_no: string;
    due_date: string | null;
    days_overdue: number;
    amount: string;
    source_sheet: string;
    source_row: number;
  }>;
}

export interface LiquidityHorizon {
  horizon_days: number;
  identified_obligations: string;
  components: {
    overdue_payables: string;
    payables_due_today: string;
    future_payables_in_horizon: string;
  };
  scheduled_receivables_in_horizon: string;
  cash_coverage_ratio: string | null;
  cash_coverage_pct: string | null;
  indicative_funding_gap: string;
}

export interface CfoRisk {
  code: string;
  severity: "high" | "medium" | "low" | "info";
  observed_value: string;
  threshold: string;
  explanation: string;
  policy_note: string;
}

export interface ManagementAction {
  priority: "high" | "medium" | "low";
  code: string;
  action: string;
}

export interface CfoIntelligence {
  lineage: {
    workspace_id: string;
    upload_id: string;
    upload_version: number;
    content_sha256: string;
    contract_version: string;
    parser_version: string;
    company_id: string;
    company_name: string;
    as_of_date: string;
    financial_year_start: string | null;
    currency: string;
    evaluation_date: string;
    is_historical_eval_override: boolean;
    utc_current_date: string;
    intelligence_engine_version: string;
    risk_policy_version: string;
    business_brief_version: string;
  };
  data_quality: {
    ar_reconciliation_status: string;
    ap_reconciliation_status: string;
    reconciliation_note: string;
    staleness_days: number;
    historical_staleness_days: number;
    current_staleness_days: number;
    is_future_dated_snapshot: boolean;
    is_currently_future_dated_snapshot: boolean;
    is_historical_eval_override: boolean;
    unsupported_transactions_note: string;
  };
  cash_and_liquidity: {
    reported_cash_and_bank: string;
    disclaimer: string;
    horizons: Record<"7d" | "14d" | "30d", LiquidityHorizon>;
  };
  receivables: SideIntelligence;
  payables: SideIntelligence;
  working_capital_exposure: { net_trade_exposure: string; note: string };
  fytd_performance: {
    available: boolean;
    income_fytd: string | null;
    expense_fytd: string | null;
    indicative_surplus_deficit: string | null;
    indicative_margin_pct: string | null;
    label: string;
  };
  statutory_exposure: {
    gst_payable: string | null;
    gst_registration_type: string | null;
    note: string;
  };
  risks: CfoRisk[];
  management_actions: ManagementAction[];
  unsupported_metrics_excluded: string[];
  accuracy_disclosure: string;
}

export interface BusinessBriefResponse {
  lineage: CfoIntelligence["lineage"];
  format_version: string;
  intelligence: CfoIntelligence;
  markdown: string;
  plain_text: string;
}

/** Matches backend MemberResponse. */
export interface WorkspaceMember {
  id: string;
  user_id: string;
  role: WorkspaceRole;
  status: string;
  display_name: string | null;
  email: string | null;
  joined_at: string;
  updated_at: string;
}

/** Matches backend MemberListResponse. */
export interface WorkspaceMemberListResponse {
  items: WorkspaceMember[];
  total: number;
}

/** Matches backend WorkspaceAgentItem. */
export interface WorkspaceAgentStatus {
  agent_id: string;
  agent_key: string;
  display_name: string;
  description: string;
  catalogue_status: string;
  entitled: boolean;
  execution_permitted: boolean;
  execution_engine_available: boolean;
  can_execute: boolean;
  can_view_reports: boolean;
  entitlement_status: string | null;
  valid_from: string | null;
  valid_until: string | null;
}

/** Matches backend WorkspaceAgentListResponse. */
export interface WorkspaceAgentListResponse {
  workspace_id: string;
  my_role: string;
  items: WorkspaceAgentStatus[];
}

/** CFO-17 persistent early-warning signal. */
export interface CfoWarningSignal {
  id: string;
  workspace_id: string;
  source_upload_id: string;
  episode_key: string;
  signal_code: string;
  severity: "info" | "low" | "medium" | "high" | "critical";
  readiness_state: "verified" | "conditional" | "incomplete" | "blocked";
  status: string;
  observed_value: string;
  threshold_rule: string;
  risk_policy_version: string;
  as_of_date: string;
  evaluation_date: string;
  rationale: string;
  acknowledged_by_user_id: string | null;
  acknowledged_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CfoWarningListResponse {
  warnings: CfoWarningSignal[];
  total: number;
}

/** CFO-18 persistent management action. */
export interface CfoManagementAction {
  id: string;
  workspace_id: string;
  source_upload_id: string;
  warning_signal_id: string | null;
  action_key: string;
  action_code: string;
  title: string;
  description: string;
  priority: "low" | "medium" | "high" | "critical";
  recommendation_state: "awaiting_decision" | "approved" | "deferred" | "rejected";
  task_state:
    | "awaiting_acceptance"
    | "active"
    | "blocked"
    | "completion_claimed"
    | "returned"
    | "independently_verified"
    | "closed"
    | "cancelled"
    | "reopened";
  outcome_state:
    | "immature"
    | "unverified"
    | "verified_favourable"
    | "verified_adverse"
    | "unchanged"
    | "disputed";
  owner_user_id: string | null;
  independent_reviewer_user_id: string | null;
  original_due_date: string | null;
  current_due_date: string | null;
  due_date_status: "unknown" | "overdue" | "scheduled";
  is_overdue: boolean;
  work_completed_date: string | null;
  completion_claimed_at: string | null;
  evidence_accepted_at: string | null;
  closed_at: string | null;
  evidence_reference: string | null;
  outcome_note: string | null;
  expected_impact_amount: string | null;
  verified_outcome_amount: string | null;
  currency: string;
  created_at: string;
  updated_at: string;
}

export interface CfoActionsSummary {
  total: number;
  open: number;
  overdue: number;
  due_date_unknown_open: number;
  awaiting_decision: number;
  independently_verified: number;
  closed: number;
}

export interface CfoActionListResponse {
  actions: CfoManagementAction[];
  summary: CfoActionsSummary;
  evaluation_date: string;
}

export interface CfoSyncResult {
  upload_id: string;
  warnings_created: number;
  warnings_total_in_snapshot: number;
  actions_created: number;
  actions_total_in_snapshot: number;
}

/** CFO-04 & CFO-05 deterministic Treasury & Working Capital payload. */
export interface TreasuryWeekRow {
  week_number: number;
  start_date: string;
  end_date: string;
  opening_cash: string;
  scheduled_receivables: string;
  scheduled_receivables_count: number;
  confirmed_payables: string;
  confirmed_payables_count: number;
  net_cash_flow: string;
  closing_cash: string;
  buffer_gap: string;
  is_negative: boolean;
  breaches_buffer: boolean;
}

export interface WorkingCapitalDaysMetric {
  days: string | null;
  numerator: string | null;
  denominator: string | null;
  period_days: number;
  available: boolean;
  reason: string | null;
}

export interface TreasuryOutlookSide {
  total: string;
  confirmed_overdue: { total: string; count: number };
  due_today: { total: string; count: number };
  due_date_unknown: { total: string; count: number };
  non_overlapping_future_bands: Record<string, { total: string; count: number }>;
  cumulative_future_windows: { "30d": string; "60d": string; "90d": string };
}

export interface TreasuryWorkingCapitalResponse {
  lineage: {
    workspace_id: string;
    upload_id: string;
    upload_version: number;
    content_sha256: string;
    company_id: string;
    company_name: string;
    as_of_date: string;
    evaluation_date: string;
    currency: string;
    engine_version: string;
  };
  treasury_cfo04: {
    opening_reported_cash: string;
    minimum_cash_buffer: string;
    minimum_projected_cash: string;
    minimum_projected_cash_week: number | null;
    peak_buffer_gap: string;
    earliest_negative_week: number | null;
    earliest_buffer_breach_week: number | null;
    outlook_30_60_90: {
      receivables: TreasuryOutlookSide;
      payables: TreasuryOutlookSide;
    };
    rolling_13_week_ladder: TreasuryWeekRow[];
    disclosure: string;
  };
  working_capital_cfo05: {
    period_days: number;
    receivables_total: string;
    payables_total: string;
    inventory_value: string | null;
    net_trade_working_capital: string;
    inventory_included_in_ntwc: boolean;
    dso: WorkingCapitalDaysMetric;
    dpo: WorkingCapitalDaysMetric;
    dio: WorkingCapitalDaysMetric;
    operating_cycle_days: string | null;
    cash_conversion_cycle_days: string | null;
    ccc_missing_components: string[];
    disclosure: string;
  };
}

/** CFO-03 Budget vs Actual & Rolling Forecast. */
export interface VarianceBlock {
  raw_variance: string;
  favourable_variance: string;
  variance_pct: string | null;
  variance_pct_reason: string | null;
  status: "favourable" | "adverse" | "on_target";
}

export interface BudgetLineResult {
  category: string;
  period_label: string;
  direction: "higher_is_better" | "lower_is_better";
  budget_amount: string;
  actual_amount: string;
  remaining_forecast_amount: string | null;
  projected_full_period: string | null;
  actual_vs_budget: VarianceBlock;
  projected_vs_budget: VarianceBlock | null;
}

export interface BudgetVarianceResponse {
  engine_version: string;
  currency: string;
  lines: BudgetLineResult[];
  summary: {
    revenue_budget: string;
    revenue_actual: string;
    revenue_projected: string | null;
    expense_budget: string;
    expense_actual: string;
    expense_projected: string | null;
    net_surplus_budget: string;
    net_surplus_actual: string;
    net_surplus_projected: string | null;
    net_variance_vs_budget: VarianceBlock;
  };
  disclosure: string;
}

/** CFO-06 Financial Performance KPIs. */
export interface KpiMetric {
  value: string | null;
  unit: string;
  available: boolean;
  reason: string | null;
}

export interface PerformanceKpiResponse {
  engine_version: string;
  currency: string;
  kpis: {
    gross_profit_amount: string | null;
    gross_margin_pct: KpiMetric;
    ebitda_margin_pct: KpiMetric;
    net_margin_pct: KpiMetric;
    operating_expense_ratio_pct: KpiMetric;
    current_ratio: KpiMetric;
    quick_ratio: KpiMetric;
    debt_to_equity: KpiMetric;
    interest_coverage: KpiMetric;
  };
  disclosure: string;
}

/** CFO-07 CVP & Break-Even Analysis. */
export interface CvpAnalysisResponse {
  engine_version: string;
  currency: string;
  unit_economics: {
    selling_price_per_unit: string;
    variable_cost_per_unit: string;
    unit_contribution_margin: string;
    contribution_margin_ratio_pct: string | null;
    contribution_margin_ratio_reason: string | null;
  };
  break_even: {
    fixed_costs: string;
    break_even_units_ceiling: number | null;
    break_even_units_exact: string | null;
    break_even_revenue: string | null;
    reason: string | null;
  };
  actual_volume_summary: {
    units_sold: string;
    total_revenue: string;
    total_variable_cost: string;
    total_contribution: string;
    operating_profit: string;
    margin_of_safety_units: string | null;
    margin_of_safety_pct: string | null;
  } | null;
  disclosure: string;
}

/** CFO-08 Make-or-Buy Decision Support. */
export interface MakeOrBuyResponse {
  engine_version: string;
  currency: string;
  volume_units: string;
  make_option: {
    fixed_cost: string;
    variable_cost_total: string;
    opportunity_cost: string;
    total_cost: string;
    effective_unit_cost: string;
  };
  buy_option: {
    purchase_cost_total: string;
    fixed_setup_cost: string;
    unavoidable_fixed_cost_retained: string;
    total_cost: string;
    effective_unit_cost: string;
  };
  comparison: {
    indicated_option: "make" | "buy" | "indifferent";
    net_advantage_amount: string;
    net_savings_if_buying: string;
    indifference_volume_units: string | null;
    indifference_reason: string | null;
  };
  disclosure: string;
}

/** CFO-09 CapEx Appraisal. */
export interface CapexAppraisalResponse {
  engine_version: string;
  currency: string;
  inputs: {
    initial_outlay: string;
    discount_rate_pct: string;
    terminal_net_cash: string;
    periods: number;
  };
  metrics: {
    npv: string;
    pv_of_future_flows: string;
    profitability_index: string | null;
    simple_payback_periods: string | null;
    discounted_payback_periods: string | null;
    irr_pct: string | null;
    irr_reason: string | null;
    is_npv_positive: boolean;
  };
  schedule: Array<{
    period: number;
    cash_flow: string;
    discounted_cash_flow: string;
    cumulative_undiscounted: string;
    cumulative_discounted: string;
  }>;
  disclosure: string;
}

/** CFO-10 Corporate Finance Summary. */
export interface CorpFinSummaryResponse {
  engine_version: string;
  currency: string;
  debt_service: {
    cash_available_for_debt_service: string | null;
    principal_due: string | null;
    interest_due: string | null;
    total_debt_service: string | null;
    dscr: string | null;
    reason: string | null;
  };
  wacc: {
    wacc_pct: string | null;
    missing_inputs: string[];
    reason: string | null;
  };
  facility_headroom: {
    committed_facility_limit: string | null;
    drawn_amount: string | null;
    undrawn_headroom: string | null;
    overdrawn_by: string | null;
  };
  disclosure: string;
}

/** CFO-11 Concentration HHI & Expected Loss. */
export interface ConcentrationHhiResponse {
  engine_version: string;
  currency: string;
  total_eligible_exposure: string;
  hhi_unit: string | null;
  hhi_10000: string | null;
  shares: Array<{ counterparty: string; amount: string; share_pct: string }>;
  reason: string | null;
  disclosure?: string;
}

export interface ExpectedLossResponse {
  engine_version: string;
  currency: string;
  expected_loss: string | null;
  worst_case_loss?: string;
  probability_sum: string;
  available: boolean;
  reason: string | null;
  disclosure?: string;
}

/** CFO-16 Growth Quality & Indicative Enterprise Value. */
export interface GrowthValueResponse {
  engine_version: string;
  currency: string;
  growth_metrics: {
    revenue_growth_pct: string | null;
    ebitda_margin_pct: string | null;
    growth_plus_margin_pct: string | null;
    roic_pct: string | null;
    economic_profit: string | null;
  };
  indicative_valuation: {
    indicative_enterprise_value: string | null;
    indicative_equity_value: string | null;
  };
  disclosure: string;
}

/** CFO-13 Executive Board Pack. */
export interface BoardPackResponse {
  board_pack_version: string;
  lineage: {
    workspace_id: string;
    upload_id: string;
    upload_version: number;
    company_id: string;
    company_name: string;
    as_of_date: string;
    evaluation_date: string;
    currency: string;
  };
  executive_summary: {
    reported_cash_and_bank: string;
    receivables_total: string;
    receivables_overdue: string;
    receivables_due_unknown_total: string;
    payables_total: string;
    payables_overdue: string;
    payables_due_unknown_total: string;
    net_trade_exposure: string;
    ar_reconciliation_status: string;
    ap_reconciliation_status: string;
  };
  treasury_summary: {
    minimum_cash_buffer: string;
    minimum_projected_cash: string;
    minimum_projected_cash_week: number | null;
    earliest_negative_week: number | null;
    earliest_buffer_breach_week: number | null;
    peak_buffer_gap: string;
  };
  warnings_summary: {
    total: number;
    active: number;
    high_or_critical: number;
    top_warnings: CfoWarningSignal[];
  };
  actions_summary: CfoActionsSummary;
  compliance_summary: ComplianceListResponse["summary"];
  disclosure: string;
  markdown: string;
}

/** CFO-12 Statutory Compliance Oversight. */
export type ComplianceCategory =
  | "gst"
  | "tds_tcs"
  | "income_tax"
  | "payroll_labour"
  | "corporate_mca"
  | "msme"
  | "fema"
  | "customs"
  | "other";

export type ComplianceStatus =
  | "open"
  | "in_preparation"
  | "pending_ca_review"
  | "filed_verified"
  | "waived_documented"
  | "not_applicable";

export interface ComplianceObligation {
  id: string;
  workspace_id: string;
  obligation_key: string;
  category: ComplianceCategory;
  title: string;
  authority_or_form: string | null;
  period_label: string;
  applicability_status: "applicable" | "not_applicable" | "pending_qualification";
  due_date: string | null;
  due_date_status: "unknown" | "overdue" | "scheduled";
  is_overdue: boolean;
  status: ComplianceStatus;
  estimated_exposure_amount: string | null;
  currency: string;
  qualified_reviewer_note: string | null;
  evidence_reference: string | null;
  verified_by_user_id: string | null;
  verified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ComplianceListResponse {
  obligations: ComplianceObligation[];
  summary: {
    total: number;
    open: number;
    confirmed_overdue: number;
    due_within_7d: number;
    due_within_30d: number;
    due_date_unknown_open: number;
    pending_ca_review: number;
    filed_verified: number;
    open_estimated_exposure: string;
  };
  evaluation_date: string;
  disclosure: string;
}

/** CFO-14 Finance Process Transformation ROI. */
export interface TransformationRoiResponse {
  engine_version: string;
  currency: string;
  close_cycle: {
    baseline_close_days: string | null;
    target_close_days: string | null;
    reduction_days: string | null;
    reduction_pct: string | null;
  };
  capacity_and_roi: {
    hours_saved_per_month: string | null;
    estimated_monthly_capacity_value: string | null;
    net_monthly_estimated_value: string | null;
    estimated_payback_months: string | null;
    payback_reason: string | null;
  };
  disclosure: string;
}

/** CFO-15 Business Partnering Scorecard. */
export interface PartneringScorecardResponse {
  engine_version: string;
  metrics: Array<{
    department: string;
    metric_name: string;
    direction: "higher_is_better" | "lower_is_better";
    target_value: string;
    actual_value: string;
    favourable_variance: string;
    variance_pct: string | null;
    status: "favourable" | "adverse" | "on_target";
  }>;
  summary: {
    total: number;
    favourable: number;
    adverse: number;
    on_target: number;
  };
  disclosure: string;
}

/** CFO-01 Diagnostic Readiness & CFO-02 Accounting Oversight. */
export interface DiagnosticReadinessResponse {
  engine_version: string;
  company_name: string;
  diagnostic_depth: "essential" | "comprehensive" | "strategic";
  overall_readiness: "verified" | "conditional" | "incomplete" | "blocked";
  counts: { verified: number; conditional: number; incomplete: number; blocked: number };
  datasets: Array<{
    dataset_name: string;
    readiness_state: "verified" | "conditional" | "incomplete" | "blocked";
    reason: string;
    notes: string | null;
  }>;
  disclosure: string;
}

export interface TrialBalanceCheckResponse {
  engine_version: string;
  currency: string;
  status: "balanced" | "out_of_balance" | "continuity_mismatch";
  is_balanced: boolean;
  line_count: number;
  total_debits: string;
  total_credits: string;
  imbalance: string;
  unmapped_account_count: number;
  unmapped_accounts: Array<{ account_code: string; account_name: string }>;
  opening_continuity_mismatch_count: number;
  opening_continuity_mismatches: Array<{
    account_code: string;
    account_name: string;
    prior_closing_net: string;
    current_opening_net: string;
    difference: string;
  }>;
  disclosure: string;
}

export interface BankReconResponse {
  engine_version: string;
  currency: string;
  is_reconciled: boolean;
  status: "reconciled" | "unreconciled_difference";
  book_balance: string;
  bank_statement_balance: string;
  adjusted_bank_balance: string;
  adjusted_book_balance: string;
  unexplained_difference: string;
  disclosure: string;
}

/** CFO-02 Trial Balance, Trading, P&L & Balance Sheet. */
export interface FinancialStatementsResponse {
  engine_version: string;
  company_name: string;
  as_of_date: string | null;
  currency: string;
  trial_balance: {
    is_balanced: boolean;
    total_debits: string;
    total_credits: string;
    imbalance: string;
    line_count: number;
    lines: Array<{
      account_code: string;
      account_name: string;
      account_type: string;
      subtype: string;
      debit: string;
      credit: string;
    }>;
  };
  statements_available: boolean;
  withheld_reason: string | null;
  trading_account: {
    sales_revenue: string;
    cogs_and_direct_expenses: string;
    gross_profit: string;
    gross_margin_pct: string | null;
  } | null;
  profit_and_loss: {
    gross_profit: string;
    other_income: string;
    indirect_operating_expenses: string;
    ebitda: string;
    depreciation: string;
    ebit: string;
    finance_costs: string;
    net_profit: string;
    net_margin_pct: string | null;
  } | null;
  balance_sheet: {
    fixed_assets_net: string;
    current_assets: string;
    total_assets: string;
    capital_and_reserves: string;
    current_period_net_profit: string;
    total_equity: string;
    non_current_liabilities: string;
    current_liabilities: string;
    total_liabilities: string;
    total_equity_and_liabilities: string;
    balance_sheet_difference: string;
    is_balance_sheet_balanced: boolean;
  } | null;
  disclosure: string;
}

export interface RunwaySimulationMonthRow {
  month_index: number;
  revenue: string;
  opex: string;
  net_cash_flow: string;
  closing_cash: string;
}

export interface RunwaySimulationResponse {
  engine_version: string;
  currency: string;
  stateless: boolean;
  snapshot_id: string | null;
  as_of_date: string;
  baseline: {
    current_cash: string;
    monthly_revenue: string;
    monthly_opex: string;
    overdue_ar: string;
    monthly_net_burn: string;
    runway_months: string | null;
    runway_reason: string | null;
  };
  simulated: {
    cash_inflow_boost: string;
    starting_cash_adjusted: string;
    adjusted_monthly_opex: string;
    month1_net_burn: string;
    runway_months: string | null;
    zero_cash_date: string | null;
    runway_status: "finite" | "self_sustaining";
    runway_reason: string | null;
    horizon_months: number;
    schedule: RunwaySimulationMonthRow[];
  };
  disclosure: string;
}
