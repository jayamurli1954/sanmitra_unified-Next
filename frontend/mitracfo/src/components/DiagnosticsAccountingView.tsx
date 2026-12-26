/**
 * CFO-01 (Diagnostic Readiness) & CFO-02 (Trial Balance & Bank-to-Book Reconciliation) view.
 * Read-only accounting oversight; zero client-side financial arithmetic.
 */

import { useState } from "react";
import {
  checkTrialBalance,
  evaluateDiagnosticReadiness,
  generateFinancialStatementsFromLines,
  generateFinancialStatementsFromXlsx,
  runBankReconciliation,
} from "../lib/apiClient";
import { formatInrExact } from "../lib/format";
import type {
  BankReconResponse,
  DiagnosticReadinessResponse,
  FinancialStatementsResponse,
  TrialBalanceCheckResponse,
} from "../types";

export function DiagnosticsAccountingView({
  token,
  workspaceId,
  workspaceName,
}: {
  token: string;
  workspaceId: string;
  workspaceName: string;
}) {
  const [depth, setDepth] = useState<"essential" | "comprehensive" | "strategic">("essential");
  const [hasBank, setHasBank] = useState(true);
  const [bankRec, setBankRec] = useState(true);
  const [bankFresh, setBankFresh] = useState(true);
  const [readiness, setReadiness] = useState<DiagnosticReadinessResponse | null>(null);

  const [tbCsv, setTbCsv] = useState("1001, Cash & Bank, 500000, 0, asset\n2001, Share Capital, 0, 500000, equity");
  const [tbRes, setTbRes] = useState<TrialBalanceCheckResponse | null>(null);

  const [bookBal, setBookBal] = useState("");
  const [bankBal, setBankBal] = useState("");
  const [deposits, setDeposits] = useState("");
  const [cheques, setCheques] = useState("");
  const [reconRes, setReconRes] = useState<BankReconResponse | null>(null);
  const [stmtRes, setStmtRes] = useState<FinancialStatementsResponse | null>(null);
  const [stmtFile, setStmtFile] = useState<File | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onCheckReadiness() {
    setBusy(true);
    setError(null);
    try {
      const res = await evaluateDiagnosticReadiness(token, workspaceId, {
        company_name: workspaceName,
        diagnostic_depth: depth,
        datasets: [
          {
            dataset_name: "Bank & Cash Statements",
            has_source_evidence: hasBank,
            reconciled: bankRec,
            is_fresh: bankFresh,
          },
        ],
      });
      setReadiness(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Readiness check failed.");
    } finally {
      setBusy(false);
    }
  }

  async function onCheckTb() {
    setBusy(true);
    setError(null);
    try {
      const lines = tbCsv
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean)
        .map((l) => {
          const [account_code, account_name, debit, credit, account_type] = l.split(",").map((s) => s.trim());
          return {
            account_code: account_code ?? "",
            account_name: account_name ?? "",
            debit: debit ?? "0",
            credit: credit ?? "0",
            account_type: account_type || undefined,
          };
        });
      const res = await checkTrialBalance(token, workspaceId, lines);
      setTbRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Trial balance check failed.");
    } finally {
      setBusy(false);
    }
  }

  async function onRunBankRecon() {
    setBusy(true);
    setError(null);
    try {
      const res = await runBankReconciliation(token, workspaceId, {
        book_balance: bookBal,
        bank_statement_balance: bankBal,
        deposits_in_transit: deposits.trim() || undefined,
        unpresented_cheques: cheques.trim() || undefined,
      });
      setReconRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Bank reconciliation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function onUploadStatements() {
    if (!stmtFile) return;
    setBusy(true);
    setError(null);
    try {
      const res = await generateFinancialStatementsFromXlsx(token, workspaceId, stmtFile);
      setStmtRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate financial statements from workbook.");
    } finally {
      setBusy(false);
    }
  }

  async function onLoadSampleStatements() {
    setBusy(true);
    setError(null);
    try {
      const res = await generateFinancialStatementsFromLines(token, workspaceId, workspaceName, [
        { account_code: "4001", account_name: "Sales Revenue", account_type: "income", subtype: "sales", debit: "0", credit: "2500000" },
        { account_code: "4101", account_name: "Other Income", account_type: "income", subtype: "other", debit: "0", credit: "75000" },
        { account_code: "5001", account_name: "Cost of Goods Sold", account_type: "expense", subtype: "cogs", debit: "1450000", credit: "0" },
        { account_code: "5101", account_name: "Operating Expenses", account_type: "expense", subtype: "indirect", debit: "425000", credit: "0" },
        { account_code: "5201", account_name: "Depreciation", account_type: "expense", subtype: "depreciation", debit: "90000", credit: "0" },
        { account_code: "5301", account_name: "Finance Cost", account_type: "expense", subtype: "finance", debit: "60000", credit: "0" },
        { account_code: "1101", account_name: "Fixed Assets", account_type: "asset", subtype: "fixed", debit: "1200000", credit: "0" },
        { account_code: "1201", account_name: "Current Assets & Cash", account_type: "asset", subtype: "current", debit: "1450000", credit: "0" },
        { account_code: "3001", account_name: "Share Capital & Reserves", account_type: "equity", subtype: "capital", debit: "0", credit: "1300000" },
        { account_code: "2101", account_name: "Term Loans", account_type: "liability", subtype: "loan", debit: "0", credit: "450000" },
        { account_code: "2201", account_name: "Current Liabilities", account_type: "liability", subtype: "creditor", debit: "0", credit: "350000" },
      ]);
      setStmtRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sample statements generation failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div>
        <h2 className="page-title">Diagnostics &amp; Accounting</h2>
        <p className="page-sub">
          CFO-01 engagement readiness &amp; CFO-02 trial balance / bank-to-book reconciliation (read-only)
        </p>
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          {error}
        </div>
      )}

      <section className="card">
        <div className="toolbar">
          <h3>Engagement Readiness Scorecard (CFO-01)</h3>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void onCheckReadiness()}>
            Evaluate Readiness
          </button>
        </div>
        <div className="kpi-grid">
          <label className="field">
            <span>Diagnostic Depth</span>
            <select value={depth} onChange={(e) => setDepth(e.target.value as typeof depth)}>
              <option value="essential">Essential</option>
              <option value="comprehensive">Comprehensive</option>
              <option value="strategic">Strategic</option>
            </select>
          </label>
          <label className="field">
            <span>Source Evidence Available</span>
            <input type="checkbox" checked={hasBank} onChange={(e) => setHasBank(e.target.checked)} />
          </label>
          <label className="field">
            <span>Reconciled</span>
            <input type="checkbox" checked={bankRec} onChange={(e) => setBankRec(e.target.checked)} />
          </label>
          <label className="field">
            <span>Fresh / Current</span>
            <input type="checkbox" checked={bankFresh} onChange={(e) => setBankFresh(e.target.checked)} />
          </label>
        </div>
        {readiness && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Overall Readiness</span>
                <span className="kpi-value">{readiness.overall_readiness.toUpperCase()}</span>
                <span className="caption">Depth: {readiness.diagnostic_depth}</span>
              </div>
            </div>
            <p className="caption">{readiness.disclosure}</p>
          </div>
        )}
      </section>

      <section className="card">
        <div className="toolbar">
          <h3>Trial Balance Integrity Check (CFO-02.03)</h3>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void onCheckTb()}>
            Verify Balance
          </button>
        </div>
        <label className="field">
          <span>One per line: Code, Name, Debit, Credit, Type (opt.)</span>
          <textarea rows={4} value={tbCsv} onChange={(e) => setTbCsv(e.target.value)} />
        </label>
        {tbRes && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Status</span>
                <span className="kpi-value">{tbRes.status.toUpperCase()}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Total Debits / Credits</span>
                <span className="kpi-value">
                  {formatInrExact(tbRes.total_debits)} / {formatInrExact(tbRes.total_credits)}
                </span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Imbalance</span>
                <span className="kpi-value">{formatInrExact(tbRes.imbalance)}</span>
              </div>
            </div>
            <p className="caption">{tbRes.disclosure}</p>
          </div>
        )}
      </section>

      <section className="card">
        <div className="toolbar">
          <h3>Bank-to-Book Reconciliation Bridge (CFO-02.07)</h3>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void onRunBankRecon()}>
            Reconcile
          </button>
        </div>
        <div className="kpi-grid">
          <label className="field">
            <span>Book Balance (INR)</span>
            <input type="text" value={bookBal} onChange={(e) => setBookBal(e.target.value)} placeholder="500000.00" />
          </label>
          <label className="field">
            <span>Bank Statement Balance (INR)</span>
            <input type="text" value={bankBal} onChange={(e) => setBankBal(e.target.value)} placeholder="500000.00" />
          </label>
          <label className="field">
            <span>Deposits in Transit</span>
            <input type="text" value={deposits} onChange={(e) => setDeposits(e.target.value)} placeholder="0.00" />
          </label>
          <label className="field">
            <span>Unpresented Cheques</span>
            <input type="text" value={cheques} onChange={(e) => setCheques(e.target.value)} placeholder="0.00" />
          </label>
        </div>
        {reconRes && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Status</span>
                <span className="kpi-value">{reconRes.status.toUpperCase()}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Adjusted Bank / Book</span>
                <span className="kpi-value">
                  {formatInrExact(reconRes.adjusted_bank_balance)} / {formatInrExact(reconRes.adjusted_book_balance)}
                </span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Unexplained Difference</span>
                <span className="kpi-value">{formatInrExact(reconRes.unexplained_difference)}</span>
              </div>
            </div>
            <p className="caption">{reconRes.disclosure}</p>
          </div>
        )}
      </section>

      <section className="card">
        <div className="toolbar">
          <div>
            <h3>Financial Statements (Trial Balance &middot; Trading &middot; P&amp;L &middot; Balance Sheet)</h3>
            <p className="caption">
              Upload an .xlsx containing a <strong>TrialBalance</strong> sheet (like the ABC Industrial demo workbooks) or load sample data.
            </p>
          </div>
          <div className="btn-row">
            <input
              type="file"
              accept=".xlsx"
              onChange={(e) => setStmtFile(e.target.files?.[0] ?? null)}
              aria-label="Upload TrialBalance xlsx"
            />
            <button type="button" className="btn btn--secondary" disabled={busy || !stmtFile} onClick={() => void onUploadStatements()}>
              Generate from .xlsx
            </button>
            <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void onLoadSampleStatements()}>
              Load Sample Statements
            </button>
          </div>
        </div>

        {stmtRes && (
          <div className="stack">
            {!stmtRes.statements_available && (
              <div className="banner banner--warning" role="alert">
                Statements withheld: {stmtRes.withheld_reason}
              </div>
            )}

            {stmtRes.statements_available && stmtRes.trading_account && stmtRes.profit_and_loss && stmtRes.balance_sheet && (
              <div className="two-col">
                <div className="card">
                  <h4 className="card-title">Trading &amp; Profit &amp; Loss Account ({stmtRes.company_name})</h4>
                  <table className="fin-table">
                    <tbody>
                      <tr><td>Sales / Direct Revenue</td><td className="num">{formatInrExact(stmtRes.trading_account.sales_revenue)}</td></tr>
                      <tr><td>Less: COGS &amp; Direct Expenses</td><td className="num">{formatInrExact(stmtRes.trading_account.cogs_and_direct_expenses)}</td></tr>
                      <tr><td><strong>Gross Profit</strong> ({stmtRes.trading_account.gross_margin_pct ?? "N/A"}%)</td><td className="num"><strong>{formatInrExact(stmtRes.trading_account.gross_profit)}</strong></td></tr>
                      <tr><td>Add: Other Income</td><td className="num">{formatInrExact(stmtRes.profit_and_loss.other_income)}</td></tr>
                      <tr><td>Less: Indirect Operating Expenses</td><td className="num">{formatInrExact(stmtRes.profit_and_loss.indirect_operating_expenses)}</td></tr>
                      <tr><td><strong>EBITDA</strong></td><td className="num"><strong>{formatInrExact(stmtRes.profit_and_loss.ebitda)}</strong></td></tr>
                      <tr><td>Less: Depreciation</td><td className="num">{formatInrExact(stmtRes.profit_and_loss.depreciation)}</td></tr>
                      <tr><td>Less: Finance Costs</td><td className="num">{formatInrExact(stmtRes.profit_and_loss.finance_costs)}</td></tr>
                      <tr><td><strong>Net Profit</strong> ({stmtRes.profit_and_loss.net_margin_pct ?? "N/A"}%)</td><td className="num"><strong>{formatInrExact(stmtRes.profit_and_loss.net_profit)}</strong></td></tr>
                    </tbody>
                  </table>
                </div>

                <div className="card">
                  <h4 className="card-title">Balance Sheet ({stmtRes.as_of_date ?? "As of date"})</h4>
                  <table className="fin-table">
                    <tbody>
                      <tr><td>Capital &amp; Reserves</td><td className="num">{formatInrExact(stmtRes.balance_sheet.capital_and_reserves)}</td></tr>
                      <tr><td>Current Period Net Profit</td><td className="num">{formatInrExact(stmtRes.balance_sheet.current_period_net_profit)}</td></tr>
                      <tr><td>Non-Current / Loan Liabilities</td><td className="num">{formatInrExact(stmtRes.balance_sheet.non_current_liabilities)}</td></tr>
                      <tr><td>Current Liabilities</td><td className="num">{formatInrExact(stmtRes.balance_sheet.current_liabilities)}</td></tr>
                      <tr><td><strong>Total Equity &amp; Liabilities</strong></td><td className="num"><strong>{formatInrExact(stmtRes.balance_sheet.total_equity_and_liabilities)}</strong></td></tr>
                      <tr><td>Fixed Assets (Net)</td><td className="num">{formatInrExact(stmtRes.balance_sheet.fixed_assets_net)}</td></tr>
                      <tr><td>Current Assets</td><td className="num">{formatInrExact(stmtRes.balance_sheet.current_assets)}</td></tr>
                      <tr><td><strong>Total Assets</strong></td><td className="num"><strong>{formatInrExact(stmtRes.balance_sheet.total_assets)}</strong></td></tr>
                      <tr><td>Difference</td><td className="num">{formatInrExact(stmtRes.balance_sheet.balance_sheet_difference)}</td></tr>
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="table-wrap">
              <h4 className="card-title">
                Trial Balance ({stmtRes.trial_balance.line_count} accounts &middot; Debits{" "}
                {formatInrExact(stmtRes.trial_balance.total_debits)} / Credits{" "}
                {formatInrExact(stmtRes.trial_balance.total_credits)})
              </h4>
              <table className="fin-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Account</th>
                    <th>Type</th>
                    <th className="num">Debit</th>
                    <th className="num">Credit</th>
                  </tr>
                </thead>
                <tbody>
                  {stmtRes.trial_balance.lines.map((l) => (
                    <tr key={l.account_code}>
                      <td>{l.account_code}</td>
                      <td>{l.account_name}</td>
                      <td>{l.account_type}{l.subtype ? ` / ${l.subtype}` : ""}</td>
                      <td className="num">{formatInrExact(l.debit)}</td>
                      <td className="num">{formatInrExact(l.credit)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="caption">{stmtRes.disclosure}</p>
          </div>
        )}
      </section>
    </div>
  );
}
