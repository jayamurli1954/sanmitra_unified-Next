"""Pure deterministic CFO-02 Financial Statements engine (Trial Balance, Trading, P&L, Balance Sheet).

Adheres strictly to approved Phase R1A GP-01..GP-15 controls:
- Read-only deterministic Decimal arithmetic; never invents balancing plugs or adjustments.
- If Trial Balance debits != credits or any line has an invalid/missing account_type,
  Trading, P&L, and Balance Sheet are strictly withheld (available=False) with an explicit reason.
- Verifies fundamental accounting equation: Assets == Equity (incl. Net Profit) + Liabilities.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any

from app.modules.mitra_cfo.engine.formatting import dec2

FINANCIAL_STATEMENTS_VERSION = "1.0.0"

_ZERO = Decimal("0.00")
_ONE_HUNDRED = Decimal("100")
_VALID_TYPES = frozenset({"asset", "liability", "equity", "income", "expense"})


@dataclass(frozen=True)
class StatementAccountLine:
    account_code: str
    account_name: str
    account_type: str
    subtype: str
    debit: Decimal
    credit: Decimal


def compute_financial_statements(
    lines: list[StatementAccountLine],
    *,
    company_name: str = "Entity",
    as_of_date: str | None = None,
    currency: str = "INR",
) -> dict[str, Any]:
    if not lines:
        raise ValueError("At least one trial balance account line is required.")

    total_debits = _ZERO
    total_credits = _ZERO
    unmapped: list[dict[str, str]] = []
    tb_rows: list[dict[str, Any]] = []

    for ln in lines:
        if not ln.account_code.strip() or not ln.account_name.strip():
            raise ValueError("account_code and account_name are required.")
        if not ln.debit.is_finite() or not ln.credit.is_finite():
            raise ValueError("Debit and credit amounts must be finite decimals.")
        if ln.debit < _ZERO or ln.credit < _ZERO:
            raise ValueError("Debit and credit amounts must be non-negative.")

        total_debits += ln.debit
        total_credits += ln.credit
        atype = (ln.account_type or "").strip().lower()
        sub = (ln.subtype or "").strip().lower()

        if atype not in _VALID_TYPES:
            unmapped.append({"account_code": ln.account_code.strip(), "account_name": ln.account_name.strip(), "account_type": atype})

        tb_rows.append(
            {
                "account_code": ln.account_code.strip(),
                "account_name": ln.account_name.strip(),
                "account_type": atype,
                "subtype": sub,
                "debit": dec2(ln.debit),
                "credit": dec2(ln.credit),
            }
        )

    imbalance = total_debits - total_credits
    is_balanced = imbalance == _ZERO

    if not is_balanced or unmapped:
        reasons = []
        if not is_balanced:
            reasons.append(f"Trial balance is out of balance by {dec2(imbalance)} {currency}.")
        if unmapped:
            reasons.append(f"{len(unmapped)} account(s) lack a valid account_type (asset/liability/equity/income/expense).")
        return {
            "engine_version": FINANCIAL_STATEMENTS_VERSION,
            "company_name": company_name,
            "as_of_date": as_of_date,
            "currency": currency,
            "trial_balance": {
                "is_balanced": is_balanced,
                "total_debits": dec2(total_debits),
                "total_credits": dec2(total_credits),
                "imbalance": dec2(imbalance),
                "line_count": len(tb_rows),
                "lines": tb_rows,
            },
            "statements_available": False,
            "withheld_reason": " ".join(reasons),
            "unmapped_accounts": unmapped,
            "trading_account": None,
            "profit_and_loss": None,
            "balance_sheet": None,
            "disclosure": (
                "Trading, P&L, and Balance Sheet are strictly withheld when the Trial Balance is out of balance "
                "or contains unmapped account types (CFO-02 / GP-02)."
            ),
        }

    # Natural-sign accumulators:
    # - Income: credit - debit
    # - Expense: debit - credit
    # - Asset: debit - credit
    # - Liability & Equity: credit - debit
    sales_rev = _ZERO
    other_income = _ZERO
    cogs_direct = _ZERO
    indirect_opex = _ZERO
    finance_costs = _ZERO
    depreciation = _ZERO
    tax_expense = _ZERO

    fixed_assets = _ZERO
    current_assets = _ZERO
    capital_and_reserves = _ZERO
    non_current_liabilities = _ZERO
    current_liabilities = _ZERO
    unrecognized_subtypes: list[dict[str, str]] = []

    known_subtypes: dict[str, frozenset[str]] = {
        "income": frozenset({"", "sales", "revenue", "operating", "other"}),
        "expense": frozenset({"", "cogs", "direct", "purchases", "indirect", "opex", "operating", "finance", "interest", "depreciation", "tax", "income_tax", "tax_expense"}),
        "asset": frozenset({"", "fixed", "contra_asset", "non_current", "current", "current_contra_asset", "cash", "bank", "receivable", "inventory"}),
        "equity": frozenset({"", "capital", "reserves", "retained_earnings", "equity"}),
        "liability": frozenset({"", "loan", "non_current", "current", "creditor", "payable", "tax_payable"}),
    }

    for ln in lines:
        atype = ln.account_type.strip().lower()
        sub = (ln.subtype or "").strip().lower()
        if sub and sub not in known_subtypes.get(atype, frozenset()):
            unrecognized_subtypes.append(
                {
                    "account_code": ln.account_code.strip(),
                    "account_name": ln.account_name.strip(),
                    "account_type": atype,
                    "subtype": sub,
                }
            )
        if atype == "income":
            net = ln.credit - ln.debit
            if sub == "other":
                other_income += net
            else:
                sales_rev += net
        elif atype == "expense":
            net = ln.debit - ln.credit
            if sub in ("cogs", "direct", "purchases"):
                cogs_direct += net
            elif sub in ("finance", "interest"):
                finance_costs += net
            elif sub == "depreciation":
                depreciation += net
            elif sub in ("tax", "income_tax", "tax_expense"):
                tax_expense += net
            else:
                indirect_opex += net
        elif atype == "asset":
            net = ln.debit - ln.credit
            if sub == "current_contra_asset":
                current_assets += net
            elif sub in ("fixed", "contra_asset", "non_current"):
                fixed_assets += net
            else:
                current_assets += net
        elif atype == "equity":
            capital_and_reserves += ln.credit - ln.debit
        elif atype == "liability":
            net = ln.credit - ln.debit
            if sub in ("loan", "non_current"):
                non_current_liabilities += net
            else:
                current_liabilities += net

    gross_profit = sales_rev - cogs_direct
    ebitda = gross_profit + other_income - indirect_opex
    ebit = ebitda - depreciation
    pbt = ebit - finance_costs
    net_profit = pbt - tax_expense

    with localcontext() as ctx:
        ctx.prec = 28
        gross_margin_pct = dec2((gross_profit / sales_rev) * _ONE_HUNDRED) if sales_rev > _ZERO else None
        net_margin_pct = dec2((net_profit / sales_rev) * _ONE_HUNDRED) if sales_rev > _ZERO else None

    total_assets = fixed_assets + current_assets
    total_equity = capital_and_reserves + net_profit
    total_liabilities = non_current_liabilities + current_liabilities
    total_eq_liab = total_equity + total_liabilities
    bs_diff = total_assets - total_eq_liab

    return {
        "engine_version": FINANCIAL_STATEMENTS_VERSION,
        "company_name": company_name,
        "as_of_date": as_of_date,
        "currency": currency,
        "trial_balance": {
            "is_balanced": True,
            "total_debits": dec2(total_debits),
            "total_credits": dec2(total_credits),
            "imbalance": dec2(_ZERO),
            "line_count": len(tb_rows),
            "lines": tb_rows,
        },
        "statements_available": True,
        "withheld_reason": None,
        "unmapped_accounts": [],
        "unrecognized_subtypes": unrecognized_subtypes,
        "trading_account": {
            "sales_revenue": dec2(sales_rev),
            "cogs_and_direct_expenses": dec2(cogs_direct),
            "gross_profit": dec2(gross_profit),
            "gross_margin_pct": gross_margin_pct,
        },
        "profit_and_loss": {
            "gross_profit": dec2(gross_profit),
            "other_income": dec2(other_income),
            "indirect_operating_expenses": dec2(indirect_opex),
            "ebitda": dec2(ebitda),
            "depreciation": dec2(depreciation),
            "ebit": dec2(ebit),
            "finance_costs": dec2(finance_costs),
            "profit_before_tax": dec2(pbt),
            "tax_expense": dec2(tax_expense),
            "net_profit": dec2(net_profit),
            "net_margin_pct": net_margin_pct,
        },
        "balance_sheet": {
            "fixed_assets_net": dec2(fixed_assets),
            "current_assets": dec2(current_assets),
            "total_assets": dec2(total_assets),
            "capital_and_reserves": dec2(capital_and_reserves),
            "current_period_net_profit": dec2(net_profit),
            "total_equity": dec2(total_equity),
            "non_current_liabilities": dec2(non_current_liabilities),
            "current_liabilities": dec2(current_liabilities),
            "total_liabilities": dec2(total_liabilities),
            "total_equity_and_liabilities": dec2(total_eq_liab),
            "balance_sheet_difference": dec2(bs_diff),
            "is_balance_sheet_balanced": bs_diff == _ZERO,
        },
        "disclosure": (
            "Prepared deterministically from balanced Trial Balance lines (CFO-02). "
            "Net margin % is computed as Net Profit divided by Sales Revenue. "
            "Management accounts only; statutory presentation, tax adjustments, and audit assurance require qualified human review (A4)."
        ),
    }


MAX_TRIAL_BALANCE_LINES = 2000


def _row_cell(row: tuple[Any, ...], idx: int | None) -> Any:
    if idx is None or idx < 0 or idx >= len(row):
        return None
    return row[idx]


def _cell_str(row: tuple[Any, ...], idx: int | None, *, field_name: str, max_len: int) -> str:
    val = _row_cell(row, idx)
    if val is None:
        return ""
    text = str(val).strip()
    if len(text) > max_len:
        raise ValueError(f"{field_name} exceeds the {max_len}-character limit.")
    return text


def parse_trial_balance_workbook(content: bytes, *, filename: str) -> dict[str, Any]:
    """Validate and parse a TrialBalance .xlsx workbook into deterministic financial statements."""
    import io

    from openpyxl import load_workbook

    from app.modules.mitra_cfo.engine.planning_performance import parse_optional_decimal
    from app.modules.mitra_cfo.ingestion.workbook_security import MAX_CELL_LENGTH, validate_xlsx_bytes

    validate_xlsx_bytes(content, filename=filename)
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        tb_sheet = next(
            (s for s in wb.sheetnames if s.strip().lower().replace(" ", "") == "trialbalance"),
            None,
        )
        if tb_sheet is None:
            raise ValueError("Workbook does not contain a 'TrialBalance' sheet.")

        company_name = "Entity"
        as_of_date = None
        sum_sheet = next((s for s in wb.sheetnames if s.strip().lower() == "summary"), None)
        if sum_sheet:
            for row in wb[sum_sheet].iter_rows(max_row=25, max_col=2, values_only=True):
                if not row or row[0] is None:
                    continue
                k = str(row[0]).strip().lower()
                v = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
                if len(v) > MAX_CELL_LENGTH:
                    raise ValueError(f"Summary field '{k}' exceeds the {MAX_CELL_LENGTH}-character limit.")
                if k == "company name" and v:
                    company_name = v[:160]
                elif k == "as of date" and v:
                    as_of_date = v[:32]

        ws = wb[tb_sheet]
        rows_iter = ws.iter_rows(values_only=True)
        raw_hdr = next(rows_iter, None) or ()
        hdr = [str(c).strip().lower() if c is not None else "" for c in raw_hdr]
        col_idx = {h: i for i, h in enumerate(hdr)}
        required_cols = ("account code", "account name", "account type", "debit", "credit")
        if not all(c in col_idx for c in required_cols):
            raise ValueError(
                "TrialBalance sheet must include columns: Account Code, Account Name, Account Type, Debit, Credit."
            )

        lines: list[StatementAccountLine] = []
        sub_i = col_idx.get("subtype")
        code_i = col_idx["account code"]
        name_i = col_idx["account name"]
        type_i = col_idx["account type"]
        debit_i = col_idx["debit"]
        credit_i = col_idx["credit"]

        for r_idx, row in enumerate(rows_iter, start=2):
            if not row or all(c is None or str(c).strip() == "" for c in row):
                continue
            if len(lines) >= MAX_TRIAL_BALANCE_LINES:
                raise ValueError(
                    f"TrialBalance sheet exceeds the maximum of {MAX_TRIAL_BALANCE_LINES} account lines."
                )
            code = _cell_str(row, code_i, field_name=f"TrialBalance row {r_idx} account code", max_len=40)
            name = _cell_str(row, name_i, field_name=f"TrialBalance row {r_idx} account name", max_len=160)
            atype = _cell_str(row, type_i, field_name=f"TrialBalance row {r_idx} account type", max_len=40)
            sub = _cell_str(row, sub_i, field_name=f"TrialBalance row {r_idx} subtype", max_len=60)
            raw_debit = _row_cell(row, debit_i)
            raw_credit = _row_cell(row, credit_i)
            d_val = parse_optional_decimal(
                str(raw_debit) if raw_debit is not None else "0",
                field_name=f"TrialBalance row {r_idx} debit",
            )
            c_val = parse_optional_decimal(
                str(raw_credit) if raw_credit is not None else "0",
                field_name=f"TrialBalance row {r_idx} credit",
            )
            lines.append(
                StatementAccountLine(
                    account_code=code,
                    account_name=name,
                    account_type=atype,
                    subtype=sub,
                    debit=d_val if d_val is not None else _ZERO,
                    credit=c_val if c_val is not None else _ZERO,
                )
            )
    finally:
        wb.close()

    return compute_financial_statements(lines, company_name=company_name, as_of_date=as_of_date)
