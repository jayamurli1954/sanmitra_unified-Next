#!/usr/bin/env python3
"""
Video 03: Generating monthly maintenance bills.

Shows the whole flow live on the demo society (after "Import Demo Data"):
period, the seven sections, Generate Bills (auto-posted), the bills table, a bill's
breakdown, recording a payment that includes an extra amount (kept as an advance),
and where Reverse is for corrections. Fails loudly if a step cannot be performed.
Run record_02_accounting.py first so this month's electricity payment is included.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from narrator import synthesize_clips, transcode_and_mux  # noqa: E402
from recorder_utils import OVERLAY_INIT_JS, ManualTimeline, login_off_camera, require  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs" / "video_manual"
RAW_DIR = OUT_DIR / "_raw"
AUDIO_DIR = OUT_DIR / "_audio"

APP_URL = os.environ.get("GRUHAMITRA_URL", "http://localhost:3006/gruhamitra/login")
EMAIL = os.environ.get("GRUHAMITRA_EMAIL", "demo.admin@gruhamitra.sanmitratech.in")
PASSWORD = os.environ["GRUHAMITRA_PASSWORD"]  # set before running; never commit it

DETAIL_FLAT = "A-101"
PAY_FLAT = "A-102"
EXTRA = 500

SCRIPT_LINES = [
    {"id": "01_intro", "text": "This video shows the most important monthly task: generating the maintenance bills, and then recording what residents pay."},
    {"id": "02_open_bills", "text": "From the Dashboard, click Generate Bills."},
    {"id": "03_period", "text": "First choose the billing month and year. We are billing December twenty twenty six. GruhaMitra checks whether bills already exist for that month."},
    {"id": "04_sec1_maint", "text": "Section one, Maintenance Base. Each flat is charged by its area, using the rate per square foot set in Settings, Billing Rules. In this society that is two rupees fifty. Leave the box empty to use that rate, or type a different rate for this month."},
    {"id": "05_sec2_water", "text": "Section two, Water Charges. The water expenses posted for the month are shared by the number of residents in each flat. The list shows each flat's current occupants, and you can adjust a count, for example when a family is away."},
    {"id": "06_sec3_fixed", "text": "Section three, Fixed Expenses. Every expense posted in Accounting for this month is listed here: security, housekeeping, lift maintenance, and the electricity bill we just paid. Tick the ones to recover, and choose how to share them, here equally per flat."},
    {"id": "07_sec4_sinking", "text": "Section four, Sinking Fund, the reserve for major long term repairs. Leave the amount empty to use the three hundred rupees per flat from Settings."},
    {"id": "08_sec5_repair", "text": "Section five, Repair Fund, for routine repairs, two hundred rupees per flat from Settings."},
    {"id": "09_sec6_corpus", "text": "Section six, Corpus Fund. Use it only when the general body has approved a corpus collection. This society has none."},
    {"id": "10_sec7_accounting", "text": "Section seven. Keep Auto post to Accounting ticked. Each bill is then posted to the books: Member Dues Receivable is debited, and maintenance income is credited."},
    {"id": "11_generate_click", "text": "Click Generate Bills. Bills are created for every flat that has a resident."},
    {"id": "12_generated_result", "text": "The December bills now appear in the table, one per occupied flat, each posted to the books, with the amount, what has been paid, and what is outstanding."},
    {"id": "13_view_details", "text": "Click View Details to see how a bill was worked out: maintenance by area, the water share, the shared expenses, and the fund contributions."},
    {"id": "14_record_pay_open", "text": "When a resident pays, click Record Payment on their flat."},
    {"id": "15_record_pay_form", "text": "Enter the amount received, check the payment date, choose the mode, such as UPI, and enter the UTR or receipt number. This resident is paying five hundred rupees more than the bill. GruhaMitra settles any older unpaid bills first, and keeps the rest as an advance for the flat."},
    {"id": "16_record_pay_submit", "text": "Click Record Payment. The bill is marked paid, and the receipt is posted to Accounting automatically."},
    {"id": "17_reverse_info", "text": "Posted bills are never deleted. If a bill is wrong, for example the occupant count changed, click Reverse. GruhaMitra posts a reversal entry, and you can then regenerate a corrected bill."},
    {"id": "18_outro", "text": "That covers monthly billing. Next: the Members directory."},
]


async def run() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/3] Synthesizing voiceover for Video 03...")
    clips = synthesize_clips("03_generate_bills_v3", SCRIPT_LINES, AUDIO_DIR, speed=0.96)
    timeline = ManualTimeline()

    print("[2/3] Recording Generate Bills walkthrough...")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, channel="chrome")
        context = await browser.new_context(
            viewport={"width": 1366, "height": 768},
            record_video_dir=str(RAW_DIR),
            record_video_size={"width": 1366, "height": 768},
        )
        await context.add_init_script(OVERLAY_INIT_JS)
        page = await context.new_page()
        page.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        timeline.reset_clock()
        await login_off_camera(page, APP_URL, EMAIL, PASSWORD, timeline)

        await timeline.narrate_banner(page, "Video 03 • Generate Bills", "Monthly maintenance billing and collections", clips["01_intro"])

        bills_tile = page.locator(".dashboard-quick-tile").filter(
            has=page.locator('.dashboard-quick-tile-label:text-is("Generate Bills")')
        ).first
        await timeline.highlight_and_narrate(page, bills_tile, "Open Generate Bills", "Dashboard → Generate Bills", clips["02_open_bills"], click_after=True)
        await page.wait_for_selector("h2.settings-section-title", timeout=25000)
        await page.wait_for_timeout(1500)

        month_sel = page.locator(".settings-form-group").filter(has=page.locator("label", has_text="Month *")).locator("select").first
        require(await month_sel.count() > 0, "month selector")
        await timeline.highlight_and_narrate(page, month_sel, "Step 1 • Billing Period", "December 2026", clips["03_period"])

        sections = [
            ("1. Maintenance Base", "04_sec1_maint", "1 • Maintenance Base", "Area × ₹2.50 per sq ft (Billing Rules)"),
            ("2. Water Charges", "05_sec2_water", "2 • Water Charges", "Water expenses ÷ residents"),
            ("3. Fixed Expenses", "06_sec3_fixed", "3 • Fixed Expenses", "This month's posted expenses"),
            ("4. Sinking Fund", "07_sec4_sinking", "4 • Sinking Fund", "₹300 per flat from Settings"),
            ("5. Repair Fund", "08_sec5_repair", "5 • Repair Fund", "₹200 per flat from Settings"),
            ("6. Corpus Fund", "09_sec6_corpus", "6 • Corpus Fund", "Only when approved by the general body"),
            ("7. Accounting Posting", "10_sec7_accounting", "7 • Accounting Posting", "Dr 12001 Member Dues • Cr Income"),
        ]
        for heading, clip_id, title, sub in sections:
            h3 = page.locator("h3", has_text=heading).first
            require(await h3.count() > 0, f"section {heading}")
            section_box = h3.locator("xpath=..")
            await timeline.highlight_and_narrate(page, section_box, title, sub, clips[clip_id])

        auto_post = page.locator("label", has_text="Auto-post to Accounting").locator("input[type=checkbox]").first
        if not await auto_post.is_checked():
            await auto_post.check()

        gen_btn = page.locator("button.settings-save-btn", has_text="Generate Bills").first
        await timeline.highlight_and_narrate(page, gen_btn, "Generate Bills", "One bill per occupied flat", clips["11_generate_click"], click_after=True, extra_pause=0.2)

        # Wait for the background job to finish and the posted December bills to show.
        existing = page.locator("h2.settings-section-title", has_text="Existing Bills for December 2026").first
        await existing.wait_for(state="visible", timeout=60000)
        row = page.locator("tbody tr", has_text=DETAIL_FLAT).first
        for _ in range(40):
            if await row.count() > 0 and "posted" in (await row.inner_text()).lower():
                break
            refresh = page.locator("button", has_text="Refresh Bills").first
            if await refresh.count() > 0:
                await refresh.click()
            await page.wait_for_timeout(1500)
        require(await row.count() > 0 and "posted" in (await row.inner_text()).lower(), "December bills generated and posted")
        await existing.scroll_into_view_if_needed()
        await page.wait_for_timeout(600)
        bills_table = existing.locator("xpath=ancestor::div[contains(@class,'settings-section')][1]").locator("table").first
        await timeline.highlight_and_narrate(page, bills_table, "December Bills Posted", "Amount • Paid • Outstanding • Status", clips["12_generated_result"])

        view_btn = row.locator("button", has_text="View Details").first
        await timeline.highlight_and_narrate(page, view_btn, f"View Details • {DETAIL_FLAT}", "How the bill was calculated", clips["13_view_details"], click_after=True, extra_pause=0.2)
        await page.wait_for_timeout(600)
        detail = row.locator("xpath=following-sibling::tr[1]")
        if await detail.count() > 0:
            await detail.scroll_into_view_if_needed()
            await timeline.glide_to(page, detail)
        await page.wait_for_timeout(4500)
        hide_btn = row.locator("button", has_text="Hide Details").first
        if await hide_btn.count() > 0:
            await hide_btn.click()
            await page.wait_for_timeout(500)

        pay_row = page.locator("tbody tr", has_text=PAY_FLAT).first
        pay_btn = pay_row.locator("button", has_text="Record Payment").first
        require(await pay_btn.count() > 0, f"Record Payment on {PAY_FLAT}")
        await timeline.highlight_and_narrate(page, pay_btn, f"Record Payment • {PAY_FLAT}", "When a resident pays", clips["14_record_pay_open"], click_after=True, extra_pause=0.2)
        modal_title = page.locator("h2", has_text=f"Record Payment - {PAY_FLAT}").first
        await modal_title.wait_for(state="visible", timeout=8000)
        modal = modal_title.locator("xpath=..")
        amount = modal.locator(".settings-form-group, div").filter(has=page.locator("label", has_text="Payment Amount")).locator("input").first
        current = float((await amount.input_value()) or 0)
        require(current > 0, "payment amount prefilled with the outstanding amount")
        await amount.fill("")
        await amount.type(f"{current + EXTRA:.2f}", delay=70)
        mode = modal.locator("select").first
        await mode.select_option("upi")
        ref = modal.locator('input[placeholder="Optional bank/UPI/receipt reference"]').first
        await ref.type("UPI 3381 9920 1210", delay=40)
        await timeline.highlight_and_narrate(page, modal, "Amount, Date, Mode & UTR", f"₹{EXTRA} extra → kept as advance", clips["15_record_pay_form"])
        submit = modal.locator("button", has_text="Record Payment").last
        await timeline.highlight_and_narrate(page, submit, "Record Payment", "Bill paid • receipt posted to Accounting", clips["16_record_pay_submit"], click_after=True, extra_pause=0.2)
        await page.wait_for_timeout(2500)
        require("paid" in (await page.locator("tbody tr", has_text=PAY_FLAT).first.inner_text()).lower(), f"{PAY_FLAT} marked paid")
        await timeline.glide_to(page, page.locator("tbody tr", has_text=PAY_FLAT).first)
        await page.wait_for_timeout(1500)

        reverse_btn = page.locator("tbody tr", has_text="A-103").first.locator("button", has_text="Reverse").first
        require(await reverse_btn.count() > 0, "Reverse button")
        await timeline.highlight_and_narrate(page, reverse_btn, "Corrections: Reverse", "Reversal entry, then regenerate", clips["17_reverse_info"])

        await timeline.narrate_banner(page, "Next • Video 04", "The Members directory", clips["18_outro"], extra_pause=0.8)
        await timeline.clear_overlay(page)
        await page.wait_for_timeout(600)

        video = page.video
        await context.close()
        await browser.close()
        raw_webm = Path(await video.path())

    output_mp4 = OUT_DIR / "03_generate_bills_module.mp4"
    print(f"[3/3] Muxing voiceover -> {output_mp4} ...")
    transcode_and_mux(raw_webm, timeline.events, output_mp4, start_offset=timeline.start_offset)
    print(f"DONE: {output_mp4}")


if __name__ == "__main__":
    asyncio.run(run())
