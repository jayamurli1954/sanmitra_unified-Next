"""OfficeMitra AI agents (ADR-018): software-agnostic snapshot, Excel source,
compliance calendar, Morning Brief assembly/rendering, and the runtime's
config/schedule/run behaviour. No DB: store and sources are faked."""
from __future__ import annotations

from datetime import date, datetime, timezone
from io import BytesIO
from urllib.parse import unquote

import pytest
from openpyxl import Workbook

from app.core.modules.registry import (
    ModuleAccessError,
    is_office_ai_agents_enabled,
    require_module_feature,
)
from app.modules.office_ai.agents import compliance_calendar, morning_brief, runtime
from app.modules.office_ai.agents.snapshot import SnapshotError, normalize_snapshot, to_decimal, to_iso_date
from app.modules.office_ai.agents.sources import upload

AS_OF = date(2026, 12, 4)


def _snapshot(**overrides) -> dict:
    base = {
        "source": "upload",
        "source_label": "Upload (Tally)",
        "as_of": "2026-12-04",
        "financial_year_start": "2026-04-01",
        "cash_and_bank": "200000",
        "income_fytd": "1600000",
        "expense_fytd": "1200000",
        "gst_payable": "18000",
        "gst_registration_type": "regular",
        "receivables": [
            {"party": "Asha Traders", "document_no": "INV-1", "document_date": "2026-09-01",
             "due_date": "2026-10-01", "outstanding": "150000"},
            {"party": "Bharat Stores", "document_no": "INV-2", "due_date": "2026-12-04", "outstanding": "40000"},
            {"party": "Chetan & Co", "document_no": "INV-3", "due_date": "2026-12-08", "outstanding": "25000"},
            {"party": "Old Debtor", "document_no": "INV-0", "due_date": "2026-07-01", "outstanding": "30000"},
        ],
        "payables": [
            {"party": "Steel Supplier", "document_no": "B-9", "due_date": "2026-12-06", "outstanding": "180000"},
            {"party": "Packaging Ltd", "document_no": "B-7", "due_date": "2026-11-20", "outstanding": "60000"},
            {"party": "Far Future", "document_no": "B-10", "due_date": "2027-02-01", "outstanding": "90000"},
        ],
    }
    base.update(overrides)
    return normalize_snapshot(base)


# --------------------------------------------------------------------------- #
# Feature flag
# --------------------------------------------------------------------------- #

def test_agents_feature_is_opt_in():
    assert not is_office_ai_agents_enabled(enabled_modules=["office_ai"])
    assert is_office_ai_agents_enabled(enabled_modules=["office_ai"], office_ai_features=["agents"])
    assert is_office_ai_agents_enabled(enabled_modules=["office_ai", "office_ai.agents"])
    with pytest.raises(ModuleAccessError):
        require_module_feature(module_key="office_ai", feature="agents", organization_type="BUSINESS",
                               enabled_modules=["office_ai"], app_key="officemitra", office_ai_features=None)


# --------------------------------------------------------------------------- #
# Snapshot contract
# --------------------------------------------------------------------------- #

def test_amount_parsing_handles_indian_export_formats():
    assert to_decimal("1,23,456.50") == to_decimal("123456.50")
    assert str(to_decimal("₹ 5,000")) == "5000.00"
    assert str(to_decimal("1,000.00 Cr")) == "-1000.00"
    assert str(to_decimal("2,500 Dr")) == "2500.00"
    assert str(to_decimal("(750)")) == "-750.00"
    with pytest.raises(SnapshotError):
        to_decimal("abc", field="x")


def test_date_parsing_accepts_common_formats():
    assert to_iso_date("04-12-2026") == "2026-12-04"
    assert to_iso_date("04/12/2026") == "2026-12-04"
    assert to_iso_date("4-Dec-2026") == "2026-12-04"
    assert to_iso_date("2026-12-04") == "2026-12-04"
    assert to_iso_date(datetime(2026, 12, 4, 10, 0)) == "2026-12-04"


def test_normalize_snapshot_drops_zero_and_advance_rows_and_requires_cash():
    snap = normalize_snapshot({
        "source": "upload", "as_of": "2026-12-04", "cash_and_bank": "10",
        "receivables": [
            {"party": "A", "outstanding": "0"},
            {"party": "B", "outstanding": "-500"},  # advance received
            {"party": "C", "outstanding": "1,000"},
        ],
    })
    assert [r["party"] for r in snap["receivables"]] == ["C"]
    assert snap["receivables"][0]["outstanding"] == "1000.00"
    with pytest.raises(SnapshotError):
        normalize_snapshot({"source": "upload", "as_of": "2026-12-04"})
    with pytest.raises(SnapshotError):
        normalize_snapshot({"source": "upload", "as_of": "2026-12-04", "cash_and_bank": "1",
                            "gst_registration_type": "weird"})


# --------------------------------------------------------------------------- #
# Excel source (any accounting software)
# --------------------------------------------------------------------------- #

def _workbook_bytes(build) -> bytes:
    wb = Workbook()
    build(wb)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_template_round_trips_through_parser():
    raw = upload.parse_workbook(upload.build_template_workbook())
    snap = normalize_snapshot(raw)
    assert snap["source"] == "upload"
    assert snap["as_of"] == "2026-12-04"
    assert snap["receivables"] == [] and snap["payables"] == []


def test_tally_style_export_with_title_rows_and_synonyms():
    def build(wb):
        ws = wb.active
        ws.title = "Balances"
        ws.append(["As on", "04-12-2026"])
        ws.append(["Cash in hand", "12,000"])
        ws.append(["Bank balance", "88,000"])
        ws.append(["GST Type", "Composition"])
        rec = wb.create_sheet("Bills Receivable")
        rec.append(["ACME Pvt Ltd"])                 # company title row
        rec.append(["Bills Receivable", None, None])  # report title row
        rec.append(["Date", "Ref. No.", "Party's Name", "Pending Amount", "Due on"])
        rec.append(["01-11-2026", "S/101", "Ravi Textiles", "45,000.00 Dr", "01-12-2026"])
        rec.append([None, None, "Grand Total", "45,000.00", None])
        pay = wb.create_sheet("Sundry Creditors")
        pay.append(["Supplier Name", "Bill No", "Bill Date", "Due Date", "Balance Due"])
        pay.append(["Kumar Metals", "P-55", "2026-11-15", "2026-12-15", 30000])

    snap = normalize_snapshot(upload.parse_workbook(_workbook_bytes(build), software="Tally"))
    assert snap["source_label"] == "Upload (Tally)"
    assert snap["cash_and_bank"] == "100000.00"  # cash + bank summed
    assert snap["gst_registration_type"] == "composition"
    assert snap["receivables"] == [{
        "party": "Ravi Textiles", "document_no": "S/101", "document_date": "2026-11-01",
        "due_date": "2026-12-01", "outstanding": "45000.00",
    }]
    assert snap["payables"][0]["party"] == "Kumar Metals"
    assert snap["payables"][0]["outstanding"] == "30000.00"


def test_payables_cr_suffix_is_owed_and_dr_is_an_advance():
    # Tally "Bills Payable" writes creditor balances as "Cr"; found live 2026-12-05
    # where every payable was dropped as an "advance".
    snap = normalize_snapshot({
        "source": "upload", "as_of": "2026-12-05", "cash_and_bank": "1",
        "receivables": [{"party": "R", "outstanding": "500 Cr"}],  # advance received
        "payables": [
            {"party": "Steel", "outstanding": "3,00,000 Cr"},
            {"party": "Advance", "outstanding": "10,000 Dr"},  # advance paid
            {"party": "Plain", "outstanding": 2500},
        ],
    })
    assert snap["receivables"] == []
    assert [(p["party"], p["outstanding"]) for p in snap["payables"]] == [
        ("Steel", "300000.00"), ("Plain", "2500.00"),
    ]


def test_financial_year_start_defaults_to_indian_fy():
    base = {"source": "upload", "cash_and_bank": "1"}
    assert normalize_snapshot({**base, "as_of": "2026-12-05"})["financial_year_start"] == "2026-04-01"
    assert normalize_snapshot({**base, "as_of": "2027-02-10"})["financial_year_start"] == "2026-04-01"
    assert normalize_snapshot({**base, "as_of": "2026-12-05",
                               "financial_year_start": "2026-01-01"})["financial_year_start"] == "2026-01-01"


def test_upload_errors_are_explained():
    with pytest.raises(SnapshotError, match="Summary"):
        upload.parse_workbook(_workbook_bytes(lambda wb: setattr(wb.active, "title", "Other")))
    with pytest.raises(SnapshotError, match="readable"):
        upload.parse_workbook(b"not a workbook")

    def no_header(wb):
        wb.active.title = "Summary"
        wb.active.append(["Cash and bank", 10])
        wb.create_sheet("Receivables").append(["foo", "bar"])

    with pytest.raises(SnapshotError, match="header row"):
        upload.parse_workbook(_workbook_bytes(no_header))


# --------------------------------------------------------------------------- #
# Compliance calendar
# --------------------------------------------------------------------------- #

def _keys(items):
    return [(i["key"], i["due_date"]) for i in items]


def test_regular_dealer_december_week():
    items = compliance_calendar.upcoming_deadlines(as_of=date(2026, 12, 5), lookahead_days=7)
    assert ("tds_deposit", "2026-12-07") in _keys(items)
    assert ("gstr1", "2026-12-11") in _keys(items)
    assert ("advance_tax", "2026-12-15") not in _keys(items)  # 10 days away
    assert all(i["note"] for i in items)
    assert items == sorted(items, key=lambda i: (i["due_date"], i["title"]))


def test_composition_dealer_gets_cmp08_not_gstr3b():
    items = compliance_calendar.upcoming_deadlines(
        as_of=date(2027, 1, 15), lookahead_days=7, gst_registration_type="composition")
    keys = [k for k, _ in _keys(items)]
    assert "cmp08" in keys and "gstr3b" not in keys and "gstr1" not in keys
    cmp = next(i for i in items if i["key"] == "cmp08")
    assert cmp["due_date"] == "2027-01-18" and cmp["period"] == "Oct–Dec 2026"


def test_march_tds_deposit_due_30_april_and_groups_toggle():
    items = compliance_calendar.upcoming_deadlines(as_of=date(2027, 4, 25), lookahead_days=7)
    assert ("tds_deposit", "2027-04-30") in _keys(items)
    assert ("gstr4", "2027-04-30") not in _keys(items)  # regular dealer
    off = compliance_calendar.upcoming_deadlines(as_of=date(2027, 4, 25), lookahead_days=7,
                                                 groups={"tds": False})
    assert "tds_deposit" not in [k for k, _ in _keys(off)]
    payroll = compliance_calendar.upcoming_deadlines(as_of=date(2026, 12, 14), lookahead_days=2,
                                                     groups={"payroll": True})
    assert {"pf", "esi"} <= {k for k, _ in _keys(payroll)}


def test_unregistered_business_has_no_gst_deadlines():
    items = compliance_calendar.upcoming_deadlines(as_of=date(2026, 12, 5), lookahead_days=20,
                                                   gst_registration_type="unregistered")
    assert not [i for i in items if i["group"] == "gst"]


# --------------------------------------------------------------------------- #
# Morning Brief
# --------------------------------------------------------------------------- #

def _brief(**snap_overrides):
    snap = _snapshot(**snap_overrides)
    deadlines = compliance_calendar.upcoming_deadlines(as_of=AS_OF, lookahead_days=7)
    return morning_brief.assemble_morning_brief(snapshot=snap, as_of=AS_OF, deadlines=deadlines,
                                                organisation_name="ACME")


def test_format_inr_uses_indian_grouping():
    assert morning_brief.format_inr("1234567.6") == "₹12,34,568"
    assert morning_brief.format_inr("999") == "₹999"
    assert morning_brief.format_inr("-150000") == "-₹1,50,000"


def test_brief_classifies_money_in_and_out():
    b = _brief()
    mi, mo = b["money_in"], b["money_out"]
    assert mi["total"] == "245000.00"
    assert mi["overdue_total"] == "180000.00"          # INV-1 (64d) + INV-0 (156d)
    assert mi["overdue_over_90_total"] == "30000.00"   # only INV-0
    assert mi["top_overdue"][0]["party"] == "Asha Traders"  # largest first
    assert mi["due_today_total"] == "40000.00"
    assert mi["due_soon_total"] == "25000.00"
    assert mo["overdue_total"] == "60000.00"
    assert mo["due_soon_total"] == "180000.00"
    assert b["payments_needed"] == "240000.00"         # overdue + this week; Feb bill excluded
    assert b["collections_expected"] == "65000.00"


def test_brief_alerts_and_focus_are_deterministic():
    b = _brief()
    titles = [a["title"] for a in b["alerts"]]
    assert "Payments due exceed cash" in titles       # 2.4L due vs 2L cash
    assert "Receivables over 90 days" in titles
    assert b["focus"][0].startswith("Follow up with Asha Traders")
    assert "₹2,40,000" in b["focus"][1]
    # 12L expense over ~8.1 months ≈ 1.48L/month → 2L cash covers ~1.4 months.
    assert b["cash_cover"]["months_of_expenses_covered"] == "1.4"


def test_stale_upload_is_flagged():
    b = _brief(as_of="2026-11-25")
    assert b["data_age_days"] == 9
    assert any(a["title"] == "Figures may be out of date" for a in b["alerts"])


def test_quiet_day_has_reassuring_focus():
    deadlines = []
    snap = normalize_snapshot({"source": "upload", "as_of": "2026-12-04", "cash_and_bank": "50000"})
    b = morning_brief.assemble_morning_brief(snapshot=snap, as_of=AS_OF, deadlines=deadlines)
    assert b["focus"] == ["Nothing urgent today: no overdue items, payments or filings in the next week."]
    assert b["cash_cover"] is None


def test_narration_prompt_carries_no_party_names_or_bill_numbers():
    prompt = morning_brief.build_narration_prompt(_brief())
    for secret in ("Asha", "Bharat", "Steel Supplier", "INV-1", "B-9"):
        assert secret not in prompt
    assert "₹2,00,000" in prompt


@pytest.mark.asyncio
async def test_narration_is_skipped_without_api_key(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "ANTHROPIC_API_KEY", "", raising=False)
    assert await morning_brief.narrate_morning_brief(_brief()) is None


def test_renderers_and_whatsapp_link():
    b = _brief()
    b["narrative"] = None
    text = morning_brief.render_text(b)
    assert text.startswith("*Morning Brief — ACME*")
    assert "Asha Traders" in text and "₹2,00,000" in text
    html = morning_brief.render_html({**b, "organisation_name": "<script>"})
    assert "&lt;script&gt;" in html and "<script>" not in html
    link = morning_brief.whatsapp_link(text, "98450 12345")
    assert link.startswith("https://wa.me/919845012345?text=")
    assert unquote(link.split("text=", 1)[1]).startswith("*Morning Brief")
    long_link = morning_brief.whatsapp_link("x" * 5000)
    assert len(unquote(long_link.split("text=", 1)[1])) <= 1800


# --------------------------------------------------------------------------- #
# Runtime: config, schedule, run
# --------------------------------------------------------------------------- #

def test_config_validation():
    clean = runtime.validate_config_values({
        "enabled": True, "send_time": "07:30", "data_source": "upload",
        "email_recipients": ["Owner@Example.com"], "whatsapp_numbers": ["+91 98450-12345", ""],
        "options": {"lookahead_days": 10, "compliance": {"payroll": True, "unknown": True}},
    })
    assert clean["email_recipients"] == ["owner@example.com"]
    assert clean["whatsapp_numbers"] == ["919845012345"]
    assert clean["options"] == {"lookahead_days": 10, "compliance": {"payroll": True}}
    for bad in ({"send_time": "25:00"}, {"data_source": "sap"}, {"email_recipients": ["nope"]},
                {"whatsapp_numbers": ["123"]}, {"options": {"lookahead_days": 0}}):
        with pytest.raises(ValueError):
            runtime.validate_config_values(bad)


def test_merge_config_layers_stored_values_over_defaults():
    cfg = runtime.merge_config("morning_brief", {"enabled": True, "options": {"compliance": {"payroll": True}}})
    assert cfg["enabled"] is True and cfg["send_time"] == "08:00"
    assert cfg["options"]["compliance"] == {"gst": True, "tds": True, "payroll": True, "advance_tax": True}
    assert cfg["options"]["lookahead_days"] == 7


def test_is_due_uses_india_time():
    cfg = {"enabled": True, "send_time": "08:00"}
    # 02:29 UTC = 07:59 IST → not yet; 02:30 UTC = 08:00 IST → due.
    assert not runtime.is_due(cfg, datetime(2026, 12, 4, 2, 29, tzinfo=timezone.utc))
    assert runtime.is_due(cfg, datetime(2026, 12, 4, 2, 30, tzinfo=timezone.utc))
    assert not runtime.is_due({**cfg, "enabled": False}, datetime(2026, 12, 4, 6, 0, tzinfo=timezone.utc))
    # 20:00 UTC on 3 Dec is already 4 Dec in India.
    assert runtime.scheduled_run_key(datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc)) == "2026-12-04"


class _FakeStore:
    def __init__(self, config=None):
        self.config = config
        self.claimed: set[tuple] = set()
        self.finished: list[dict] = []

    async def claim_run(self, *, tenant_id, agent_key, run_key, trigger):
        key = (tenant_id, agent_key, run_key)
        if key in self.claimed:
            return None
        self.claimed.add(key)
        return {"id": f"run-{len(self.claimed)}", "trigger": trigger}

    async def get_config(self, *, tenant_id, agent_key):
        return self.config

    async def finish_run(self, *, tenant_id, run_id, status, output=None, deliveries=None, error=None):
        doc = {"id": run_id, "status": status, "output": output, "deliveries": deliveries or [], "error": error}
        self.finished.append(doc)
        return doc


@pytest.fixture
def fake_runtime(monkeypatch):
    fake = _FakeStore(config={"enabled": True, "channels": {"email": False, "whatsapp": True},
                              "whatsapp_numbers": ["9845012345"]})
    monkeypatch.setattr(runtime, "store", fake)

    async def _resolve(**kwargs):
        return _snapshot()

    monkeypatch.setattr(runtime, "resolve_snapshot", _resolve)
    return fake


NOW = datetime(2026, 12, 4, 3, 0, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_scheduled_run_happens_once_per_day(fake_runtime):
    kwargs = dict(tenant_id="t1", tenant={"display_name": "ACME"}, agent_key="morning_brief",
                  trigger="scheduled", deliver=True, now_utc=NOW, narrate=False)
    first = await runtime.run_agent(**kwargs)
    assert first["status"] == "succeeded"
    assert first["output"]["brief"]["organisation_name"] == "ACME"
    assert "whatsapp_link_builder" not in first["output"]
    wa = [d for d in first["deliveries"] if d["channel"] == "whatsapp"]
    assert wa and wa[0]["link"].startswith("https://wa.me/919845012345")
    assert await runtime.run_agent(**kwargs) is None  # second worker / restart: no duplicate


@pytest.mark.asyncio
async def test_manual_preview_does_not_deliver(fake_runtime):
    run = await runtime.run_agent(tenant_id="t1", tenant={}, agent_key="morning_brief",
                                  trigger="manual", deliver=False, now_utc=NOW, narrate=False)
    assert run["status"] == "succeeded"
    assert [d["channel"] for d in run["deliveries"]] == ["in_app"]


@pytest.mark.asyncio
async def test_missing_data_fails_the_run_with_a_clear_message(fake_runtime, monkeypatch):
    async def _no_data(**kwargs):
        raise SnapshotError("no data uploaded yet")

    monkeypatch.setattr(runtime, "resolve_snapshot", _no_data)
    run = await runtime.run_agent(tenant_id="t1", tenant={}, agent_key="morning_brief",
                                  trigger="manual", deliver=False, now_utc=NOW, narrate=False)
    assert run["status"] == "failed" and "no data uploaded" in run["error"]


# --------------------------------------------------------------------------- #
# Demo tenant provisioning helper
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_ensure_tenant_modules_adds_flags_without_dropping_existing(monkeypatch):
    from app.core.tenants import service as tenants_service

    calls = []

    async def _get(tenant_id):
        return {"tenant_id": tenant_id, "enabled_modules": ["accounting", "business", "office_ai", "office_ai.review"]}

    async def _update(**kwargs):
        calls.append(kwargs)
        return {}

    monkeypatch.setattr(tenants_service, "get_tenant", _get)
    monkeypatch.setattr(tenants_service, "update_tenant_entitlements", _update)

    added = await tenants_service.ensure_tenant_modules(
        tenant_id="demo", modules=["office_ai", "Office_AI.Agents"], updated_by="system")
    assert added is True
    assert calls[0]["enabled_modules"] == ["accounting", "business", "office_ai", "office_ai.review", "office_ai.agents"]

    async def _get_with(tenant_id):
        return {"tenant_id": tenant_id, "enabled_modules": ["office_ai", "office_ai.agents"]}

    monkeypatch.setattr(tenants_service, "get_tenant", _get_with)
    calls.clear()
    assert await tenants_service.ensure_tenant_modules(
        tenant_id="demo", modules=["office_ai.agents"], updated_by="system") is False
    assert calls == []  # nothing new → no write
