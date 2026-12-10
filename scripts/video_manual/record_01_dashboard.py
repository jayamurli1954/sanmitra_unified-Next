#!/usr/bin/env python3
"""
Video 01: GruhaMitra Login & Dashboard Overview.
Logs in as the demo society admin, highlights the 4 KPI summary cards,
Recent Activity, and every Quick Actions module button on the Dashboard,
with synchronized Kokoro voiceover narration -> MP4.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from narrator import synthesize_clips, transcode_and_mux  # noqa: E402
from recorder_utils import ManualTimeline, OVERLAY_INIT_JS  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs" / "video_manual"
RAW_DIR = OUT_DIR / "_raw"
AUDIO_DIR = OUT_DIR / "_audio"

APP_URL = os.environ.get("GRUHAMITRA_URL", "http://localhost:3006/gruhamitra/login")
EMAIL = os.environ.get("GRUHAMITRA_EMAIL", "demo.admin@gruhamitra.sanmitratech.in")
PASSWORD = os.environ["GRUHAMITRA_PASSWORD"]  # set before running; never commit it

SCRIPT_LINES = [
    {"id": "01_intro", "text": "In this first video, we sign in as the society administrator and tour the Dashboard."},
    {"id": "02_email", "text": "Enter your registered society administrator email address."},
    {"id": "03_password", "text": "Enter your password and click Sign In to open the dashboard."},
    {"id": "04_dashboard_welcome", "text": "This is the Dashboard, the control panel for your society's operations and finances."},
    {"id": "05_kpi_balance", "text": "At the top, Society Balance shows the money currently held in cash and in the bank."},
    {"id": "06_kpi_billing", "text": "This Month Billing shows the total maintenance billed for the latest billing month."},
    {"id": "07_kpi_dues", "text": "Dues Pending is the amount residents still owe, so you know whom to follow up with."},
    {"id": "08_kpi_complaints", "text": "Complaints Open shows active resident issues awaiting resolution."},
    {"id": "09_recent_activity", "text": "Recent Activity lists the latest bills and payments received."},
    {"id": "10_qa_intro", "text": "On the left, Quick Actions gives one-click access to all fourteen core modules. Let us walk through each one."},
    {"id": "11_qa_accounting", "text": "One: Accounting. Manage your Chart of Accounts, Receipt, Payment, Journal, and Transfer vouchers, plus financial reports."},
    {"id": "12_qa_bills", "text": "Two: Generate Bills. Create monthly maintenance bills, apply charges, and post invoices to flats."},
    {"id": "13_qa_members", "text": "Three: Members. Maintain flats, owners, tenants, and resident directory records."},
    {"id": "14_qa_find_society", "text": "Four: Find Society. Search and discover registered housing societies."},
    {"id": "15_qa_memberships", "text": "Five: My Memberships. View societies and units linked to your account."},
    {"id": "16_qa_join_requests", "text": "Six: Join Requests. Review and approve new resident onboarding requests."},
    {"id": "17_qa_complaints", "text": "Seven: Complaints. Track, assign, and resolve resident service requests."},
    {"id": "18_qa_visitors", "text": "Eight: Visitors. Log gate entries, approvals, and visitor passes."},
    {"id": "19_qa_facilities", "text": "Nine: Facilities. Manage clubhouse, hall, and amenity bookings."},
    {"id": "20_qa_reports", "text": "Ten: Reports. Access operational, billing, and collection summaries."},
    {"id": "21_qa_message", "text": "Eleven: Message. Send society notices, circulars, and announcements."},
    {"id": "22_qa_meeting", "text": "Twelve: Meeting. Schedule committee and general body meetings with minutes."},
    {"id": "23_qa_assets", "text": "Thirteen: Society Assets. Track society equipment, maintenance schedules, and asset registers."},
    {"id": "24_qa_settings", "text": "Fourteen: Settings. Configure society profile, billing rules, roles, taxes, and system preferences."},
    {"id": "25_outro", "text": "That is the Dashboard. Next, we look at the Accounting module in detail."},
]

QUICK_ACTION_STEPS = [
    ("Accounting", "11_qa_accounting", "1 / 14 • Accounting", "Chart of accounts, vouchers & ledgers"),
    ("Generate Bills", "12_qa_bills", "2 / 14 • Generate Bills", "Monthly maintenance billing & invoices"),
    ("Members", "13_qa_members", "3 / 14 • Members", "Flats, owners & resident directory"),
    ("Find Society", "14_qa_find_society", "4 / 14 • Find Society", "Search registered housing societies"),
    ("My Memberships", "15_qa_memberships", "5 / 14 • My Memberships", "View linked society memberships"),
    ("Join Requests", "16_qa_join_requests", "6 / 14 • Join Requests", "Approve resident onboarding requests"),
    ("Complaints", "17_qa_complaints", "7 / 14 • Complaints", "Track & resolve resident service tickets"),
    ("Visitors", "18_qa_visitors", "8 / 14 • Visitors", "Gate entry logs & visitor passes"),
    ("Facilities", "19_qa_facilities", "9 / 14 • Facilities", "Amenity & clubhouse bookings"),
    ("Reports", "20_qa_reports", "10 / 14 • Reports", "Operational & collection reports"),
    ("Message", "21_qa_message", "11 / 14 • Message", "Notices, circulars & announcements"),
    ("Meeting", "22_qa_meeting", "12 / 14 • Meeting", "Committee & AGM scheduling"),
    ("Society Assets", "23_qa_assets", "13 / 14 • Society Assets", "Fixed asset register & tracking"),
    ("Settings", "24_qa_settings", "14 / 14 • Settings", "Society configuration & preferences"),
]


async def run() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/3] Synthesizing Kokoro voiceover clips for Video 01...")
    clips = synthesize_clips("01_dashboard", SCRIPT_LINES, AUDIO_DIR)

    timeline = ManualTimeline()
    raw_webm: Path | None = None

    print("[2/3] Recording Login & Dashboard Overview with Playwright...")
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

        await page.goto(APP_URL, wait_until="networkidle")
        await page.wait_for_selector('input[type="email"]', timeout=20000)
        await page.wait_for_timeout(500)
        timeline.mark_start()

        await timeline.narrate_banner(
            page,
            "GruhaMitra Training Manual • Video 01",
            "Login & Complete Dashboard Overview",
            clips["01_intro"],
        )

        email_input = page.locator('input[type="email"]').first
        await timeline.highlight_and_narrate(
            page, email_input, "Step 1 • Enter Email", EMAIL, clips["02_email"], click_after=True
        )
        await email_input.fill(EMAIL)
        await page.wait_for_timeout(300)

        pw_input = page.locator('input[type="password"]').first
        sign_in_btn = page.locator('button[type="submit"]').first
        await timeline.highlight_and_narrate(
            page, pw_input, "Step 2 • Enter Password & Sign In", "Authenticate as Society Administrator", clips["03_password"], click_after=True
        )
        await pw_input.fill(PASSWORD)
        await timeline.glide_to(page, sign_in_btn)
        await sign_in_btn.click()

        await page.wait_for_selector(".dashboard-quick-actions", timeout=25000)
        await page.wait_for_timeout(1200)
        await timeline.clear_overlay(page)

        await timeline.narrate_banner(
            page,
            "GruhaMitra Dashboard",
            "Central Control Panel for Society Operations",
            clips["04_dashboard_welcome"],
        )

        kpi_cards = page.locator(".dashboard-metric-card")
        kpi_meta = [
            (0, "05_kpi_balance", "KPI 1 • Society Balance", "Current cash & bank balance"),
            (1, "06_kpi_billing", "KPI 2 • This Month Billing", "Current cycle maintenance billing"),
            (2, "07_kpi_dues", "KPI 3 • Dues Pending", "Outstanding member receivables"),
            (3, "08_kpi_complaints", "KPI 4 • Complaints Open", "Active resident service tickets"),
        ]
        for idx, clip_id, title, sub in kpi_meta:
            await timeline.highlight_and_narrate(page, kpi_cards.nth(idx), title, sub, clips[clip_id])

        recent_panel = page.locator(".dashboard-recent-activity, .dashboard-section-title:has-text('Recent Activity')").first
        await timeline.highlight_and_narrate(
            page, recent_panel, "Recent Activity", "Latest bills, receipts, and society events", clips["09_recent_activity"]
        )

        qa_panel = page.locator(".dashboard-quick-actions").first
        await timeline.highlight_and_narrate(
            page, qa_panel, "Quick Actions Menu", "All 14 modules accessible from the Dashboard", clips["10_qa_intro"]
        )

        for label_text, clip_id, title, sub in QUICK_ACTION_STEPS:
            tile = page.locator(".dashboard-quick-tile").filter(
                has=page.locator(f'.dashboard-quick-tile-label:text-is("{label_text}")')
            ).first
            if await tile.count() > 0:
                await timeline.highlight_and_narrate(page, tile, title, sub, clips[clip_id])

        await timeline.narrate_banner(
            page,
            "End of Video 01",
            "Next Module: Video 02 — Accounting",
            clips["25_outro"],
            extra_pause=0.8,
        )
        await timeline.clear_overlay(page)
        await page.wait_for_timeout(600)

        video = page.video
        await context.close()
        await browser.close()
        raw_webm = Path(await video.path())

    output_mp4 = OUT_DIR / "01_login_and_dashboard_overview.mp4"
    print(f"[3/3] Transcoding & muxing voiceover -> {output_mp4} ...")
    transcode_and_mux(raw_webm, timeline.events, output_mp4, start_offset=timeline.start_offset)
    print(f"DONE: {output_mp4}")


if __name__ == "__main__":
    asyncio.run(run())
