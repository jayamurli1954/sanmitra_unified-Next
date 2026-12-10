#!/usr/bin/env python3
"""
Video 02: GruhaMitra Accounting module.

Every step really happens on screen and fails loudly if a control is missing:
- Chart of Accounts: add a new expense account, then rename it.
- Receipt Voucher: other income (a clubhouse booking); credit Facility Booking
  Income, debit Bank. Maintenance payments go through Record Payment (video 03).
- Payment Voucher: common-area electricity, debit the expense, credit Bank.
- Journal and Transfer vouchers explained; Trial Balance generated.

The presenter clip greets and signs off, so the narration has no welcome or thank-you.
Expects the demo society loaded with "Import Demo Data" (Settings > Data & Security).
"""
from __future__ import annotations

import asyncio
import os
import random
import sys
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from narrator import synthesize_clips, transcode_and_mux  # noqa: E402
from recorder_utils import (  # noqa: E402
    OVERLAY_INIT_JS,
    ManualTimeline,
    login_off_camera,
    require,
    select_searchable,
)

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs" / "video_manual"
RAW_DIR = OUT_DIR / "_raw"
AUDIO_DIR = OUT_DIR / "_audio"

APP_URL = os.environ.get("GRUHAMITRA_URL", "http://localhost:3006/gruhamitra/login")
EMAIL = os.environ.get("GRUHAMITRA_EMAIL", "demo.admin@gruhamitra.sanmitratech.in")
PASSWORD = os.environ["GRUHAMITRA_PASSWORD"]  # set before running; never commit it

RECEIPT_FLAT = "A-203"
RECEIPT_RESIDENT = "Venkatesh Murthy"
RECEIPT_AMOUNT = "1500"

SCRIPT_LINES = [
    {"id": "01_intro", "text": "This video covers the Accounting module: the chart of accounts, the five kinds of voucher, and the financial reports."},
    {"id": "02_open_accounting", "text": "From the Dashboard, click Accounting."},
    {"id": "03_submenus_overview", "text": "The Accounting menu has six parts: Chart of Accounts, Receipt Voucher, Payment Voucher, Journal Voucher, Transfer Voucher, and Accounting Reports."},
    {"id": "04_coa_tab", "text": "Chart of Accounts lists every ledger account with its code, type, and current balance. Codes are five digits: ten thousands for assets, twenty thousands for liabilities, thirty thousands for funds, forty thousands for income, and fifty thousands for expenses."},
    {"id": "05_coa_add_btn", "text": "To add an account, click Add Account."},
    {"id": "06_coa_code_rule", "text": "Enter an unused five-digit code in the right range, the account name, and the account type. Here we add an expense account for generator diesel."},
    {"id": "07_coa_desc_save", "text": "Add a short description, then click Create Account. The new account appears in the list."},
    {"id": "08_coa_edit_name", "text": "Codes never change, but names can. Click Edit Name, type the new name, and click Save."},
    {"id": "09_receipt_tab", "text": "Receipt Voucher records money coming in. Every voucher follows the double-entry rule: the debit total must equal the credit total."},
    {"id": "10_receipt_amount", "text": "Use Receipt Voucher for income other than maintenance. Maintenance payments are recorded with Record Payment on the bill, which we cover in the next video. Here a resident has paid fifteen hundred rupees to book the clubhouse. Enter the amount received."},
    {"id": "11_receipt_credit", "text": "For the credit account, type to search and choose Facility Booking Income, because this is income for the society. You can also pick the flat, for your records."},
    {"id": "12_receipt_details", "text": "Enter who paid and the UTR or cheque number, choose the bank account the money went into, which is the debit side, and add a narration."},
    {"id": "13_receipt_post", "text": "Click Post Receipt. The voucher gets a number and appears under Recent Receipts."},
    {"id": "14_payment_tab", "text": "Payment Voucher records money going out. The expense account is debited and the bank or cash account is credited with the same amount."},
    {"id": "15_payment_amount", "text": "Here we pay this month's common area electricity bill. Enter the amount and the month it belongs to."},
    {"id": "16_payment_accounts", "text": "Choose the expense account, the payee, the UTR number, and the bank account it was paid from."},
    {"id": "17_payment_post", "text": "Click Post Payment. Expenses posted for a month can be shared out in that month's maintenance bills."},
    {"id": "18_journal_tab", "text": "Journal Voucher is for adjustments that do not involve cash or bank, such as corrections. You can add several debit and credit lines, and it only posts when both totals match."},
    {"id": "19_transfer_tab", "text": "Transfer Voucher moves money between your own accounts, for example depositing cash into the bank."},
    {"id": "20_reports_tab", "text": "Accounting Reports offers Trial Balance, Profit and Loss, Balance Sheet, Ledger Statement, Day Book, and Cash Flow."},
    {"id": "21_trial_balance", "text": "Let us generate the Trial Balance as on today. Total debits equal total credits, which confirms the books are balanced."},
    {"id": "22_outro", "text": "That is the Accounting module. Next: generating the monthly maintenance bills."},
]


async def run() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/3] Synthesizing voiceover for Video 02...")
    clips = synthesize_clips("02_accounting_v3", SCRIPT_LINES, AUDIO_DIR, speed=0.96)

    timeline = ManualTimeline()
    new_code = str(random.randint(53100, 53899))

    print("[2/3] Recording Accounting walkthrough...")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, channel="chrome")
        context = await browser.new_context(
            viewport={"width": 1366, "height": 768},
            record_video_dir=str(RAW_DIR),
            record_video_size={"width": 1366, "height": 768},
        )
        await context.add_init_script(OVERLAY_INIT_JS)
        page = await context.new_page()
        timeline.reset_clock()
        await login_off_camera(page, APP_URL, EMAIL, PASSWORD, timeline)

        await timeline.narrate_banner(page, "Video 02 • Accounting", "Chart of accounts, vouchers and reports", clips["01_intro"])

        acc_tile = page.locator(".dashboard-quick-tile").filter(
            has=page.locator('.dashboard-quick-tile-label:text-is("Accounting")')
        ).first
        await timeline.highlight_and_narrate(page, acc_tile, "Open Accounting", "Dashboard → Accounting", clips["02_open_accounting"], click_after=True)
        await page.wait_for_selector(".settings-nav-item", timeout=20000)
        await page.wait_for_timeout(1200)

        nav_bar = page.locator(".settings-sidebar, .settings-nav").first
        await timeline.highlight_and_narrate(page, nav_bar, "Accounting Menu", "Six parts", clips["03_submenus_overview"])

        # 1. Chart of Accounts
        coa_tab = page.locator(".settings-nav-item", has_text="Chart of Accounts").first
        await timeline.highlight_and_narrate(page, coa_tab, "1 • Chart of Accounts", "Five-digit codes by account type", clips["04_coa_tab"], click_after=True)
        await page.wait_for_timeout(900)

        add_btn = page.locator("button", has_text="+ Add Account").first
        require(await add_btn.count() > 0, "Add Account button")
        await timeline.highlight_and_narrate(page, add_btn, "Add Account", "Opens the new account form", clips["05_coa_add_btn"], click_after=True)
        await page.wait_for_timeout(500)

        code_inp = page.locator('input[placeholder*="11001"]').first
        name_inp = page.locator('input[placeholder*="Cash in Hand"]').first
        type_sel = page.locator("form.settings-form select").first
        desc_inp = page.locator('textarea[placeholder*="Brief description"]').first
        await code_inp.type(new_code, delay=70)
        await name_inp.type("Generator Diesel Expense", delay=35)
        await type_sel.select_option("expense")
        await timeline.highlight_and_narrate(page, code_inp, "Code, Name & Type", f"{new_code} • 5xxxx = Expense", clips["06_coa_code_rule"])
        await desc_inp.type("Diesel for the society's backup generator", delay=25)
        create_btn = page.locator('button[type="submit"]', has_text="Create Account").first
        await timeline.highlight_and_narrate(page, create_btn, "Create Account", "Saves it to the chart", clips["07_coa_desc_save"], click_after=True)
        await page.wait_for_timeout(1500)

        search = page.locator('input[placeholder="Search by code or name..."]').first
        await search.fill(new_code)
        await page.wait_for_timeout(700)
        row = page.locator("tbody tr", has_text=new_code).first
        require(await row.count() > 0, f"new account {new_code} listed")
        edit_btn = row.locator("button", has_text="Edit Name").first
        await timeline.highlight_and_narrate(page, edit_btn, "Edit Name", "Names can change; codes cannot", clips["08_coa_edit_name"], click_after=True)
        inline = row.locator("input").first
        await inline.fill("")
        await inline.type("Generator Diesel & Fuel Expense", delay=35)
        save_btn = row.locator("button", has_text="Save").first
        await timeline.glide_to(page, save_btn)
        await save_btn.click()
        await page.wait_for_timeout(1300)

        # 2. Receipt Voucher
        receipt_tab = page.locator(".settings-nav-item", has_text="Receipt Voucher").first
        await timeline.highlight_and_narrate(page, receipt_tab, "2 • Receipt Voucher", "Debit total = Credit total", clips["09_receipt_tab"], click_after=True)
        await page.wait_for_timeout(1200)

        amount = page.locator(".settings-form-group").filter(has=page.locator("label", has_text="Total Amount")).locator("input").first
        await amount.type(RECEIPT_AMOUNT, delay=90)
        await timeline.highlight_and_narrate(page, amount, "Other Income", f"₹{RECEIPT_AMOUNT} clubhouse booking • maintenance → Record Payment", clips["10_receipt_amount"])

        credit_group = await select_searchable(page, "Account (Credit)", "41004")
        require("41004" in await credit_group.inner_text(), "credit account 41004 selected")
        await select_searchable(page, "Flat (For Auto-Allocation)", RECEIPT_FLAT)
        await timeline.highlight_and_narrate(page, credit_group, "Credit: 41004 Facility Booking Income", f"Booked by flat {RECEIPT_FLAT}", clips["11_receipt_credit"])

        received_from = page.locator('input[placeholder="Name to print on receipt"]').first
        await received_from.type(RECEIPT_RESIDENT, delay=40)
        await page.locator('input[placeholder="e.g. CHQ 123456"]').first.type("UTR 4471 2093 1203", delay=40)
        bank_group = await select_searchable(page, "Received In (Bank/Cash Account)", "11010")
        narration = page.locator('input[placeholder="Enter receipt details..."]').first
        await narration.type(f"Clubhouse booking 20 Dec 2026 - {RECEIPT_FLAT}", delay=30)
        await timeline.highlight_and_narrate(page, bank_group, "Debit: 11010 Bank Account", "Payer, UTR and narration", clips["12_receipt_details"])

        post_receipt = page.locator('button[type="submit"]', has_text="Post Receipt").first
        await timeline.highlight_and_narrate(page, post_receipt, "Post Receipt", "Numbered voucher, Dr = Cr", clips["13_receipt_post"], click_after=True, extra_pause=0.2)
        ok_msg = page.locator("text=Receipt created!").first
        await ok_msg.wait_for(state="visible", timeout=10000)
        await page.wait_for_timeout(1800)
        recent_receipts = page.locator("h3", has_text="Recent Receipts").first
        await recent_receipts.scroll_into_view_if_needed()
        require(await page.locator("tbody tr", has_text=RECEIPT_RESIDENT).count() + await page.locator("tbody tr", has_text=RECEIPT_FLAT).count() > 0, "receipt listed")
        await page.wait_for_timeout(2200)

        # 3. Payment Voucher
        payment_tab = page.locator(".settings-nav-item", has_text="Payment Voucher").first
        await timeline.highlight_and_narrate(page, payment_tab, "3 • Payment Voucher", "Dr Expense • Cr Bank/Cash", clips["14_payment_tab"], click_after=True)
        await page.wait_for_timeout(1200)
        pay_amount = page.locator(".settings-form-group").filter(has=page.locator("label", has_text="Total Amount")).locator("input").first
        await pay_amount.type("4200", delay=80)
        await timeline.highlight_and_narrate(page, pay_amount, "Amount & Month", "₹4,200 • December 2026", clips["15_payment_amount"])

        expense_group = await select_searchable(page, "Account (Debit)", "53006")
        await page.locator('input[placeholder="Name to print on payment voucher"]').first.type("BESCOM", delay=50)
        await page.locator('input[placeholder="e.g. UTR12345"]').first.type("UTR 8812 6650 4521", delay=40)
        await select_searchable(page, "Paid From (Bank/Cash Account)", "11010")
        await page.locator('input[placeholder="Enter payment details..."]').first.type("Common area electricity - December 2026", delay=25)
        await timeline.highlight_and_narrate(page, expense_group, "Debit: 53006 Common Area Electricity", "Paid to BESCOM from 11010 Bank", clips["16_payment_accounts"])

        post_payment = page.locator('button[type="submit"]', has_text="Post Payment").first
        await timeline.highlight_and_narrate(page, post_payment, "Post Payment", "Flows into this month's bills", clips["17_payment_post"], click_after=True, extra_pause=0.2)
        await page.locator("text=Payment created!").first.wait_for(state="visible", timeout=10000)
        await page.wait_for_timeout(1800)
        await page.locator("h3", has_text="Recent Payments").first.scroll_into_view_if_needed()
        require(await page.locator("tbody tr", has_text="BESCOM").count() + await page.locator("tbody tr", has_text="electricity").count() > 0, "payment listed")
        await page.wait_for_timeout(2200)

        # 4. Journal Voucher
        journal_tab = page.locator(".settings-nav-item", has_text="Journal Voucher").first
        await timeline.highlight_and_narrate(page, journal_tab, "4 • Journal Voucher", "Adjustments; totals must match", clips["18_journal_tab"], click_after=True)
        await page.wait_for_timeout(900)

        # 5. Transfer Voucher
        transfer_tab = page.locator(".settings-nav-item", has_text="Transfer Voucher").first
        await timeline.highlight_and_narrate(page, transfer_tab, "5 • Transfer Voucher", "Between your own cash and bank accounts", clips["19_transfer_tab"], click_after=True)
        await page.wait_for_timeout(900)

        # 6. Reports + Trial Balance
        reports_tab = page.locator(".settings-nav-item", has_text="Accounting Reports").first
        await timeline.highlight_and_narrate(page, reports_tab, "6 • Accounting Reports", "TB • P&L • BS • Ledger • Day Book • Cash Flow", clips["20_reports_tab"], click_after=True)
        await page.wait_for_timeout(1000)
        tb_btn = page.locator("button", has_text="Trial Balance").first
        await tb_btn.click()
        await page.wait_for_timeout(500)
        gen_btn = page.locator("button", has_text="Generate Report").first
        require(await gen_btn.count() > 0, "Generate Report button")
        await timeline.glide_to(page, gen_btn)
        await gen_btn.click()
        await page.wait_for_timeout(2500)
        total_row = page.locator("tr", has_text="Total").last
        require(await total_row.count() > 0, "trial balance totals row")
        await timeline.highlight_and_narrate(page, total_row, "Trial Balance", "Total Debit = Total Credit", clips["21_trial_balance"])

        await timeline.narrate_banner(page, "Next • Video 03", "Generating the monthly maintenance bills", clips["22_outro"], extra_pause=0.8)
        await timeline.clear_overlay(page)
        await page.wait_for_timeout(600)

        video = page.video
        await context.close()
        await browser.close()
        raw_webm = Path(await video.path())

    output_mp4 = OUT_DIR / "02_accounting_module.mp4"
    print(f"[3/3] Muxing voiceover -> {output_mp4} ...")
    transcode_and_mux(raw_webm, timeline.events, output_mp4, start_offset=timeline.start_offset)
    print(f"DONE: {output_mp4}")


if __name__ == "__main__":
    asyncio.run(run())
