#!/usr/bin/env python3
"""
Video 15: GruhaMitra Settings.

Walks the sixteen Settings submenus on the demo society, describing only what each
tab really contains, and saves Society Profile, Billing Rules and Late Fee, checking
that each save reports success. Fails loudly if a tab or save is missing.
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

SCRIPT_LINES = [
    {"id": "01_intro", "text": "This video covers Settings, where you configure your society. There are sixteen sections, and we go through each one."},
    {"id": "02_open_settings", "text": "From the Dashboard, click Settings."},
    {"id": "03_sidebar", "text": "The sixteen sections are listed on the left, from Society Profile down to Staff Registry."},
    {"id": "04_society_profile", "text": "One, Society Profile: the society's name, registration number and date, PAN, GST number, address, contact details, bank account, logo, and the month your financial year starts."},
    {"id": "05_society_save", "text": "After making changes, click Save Changes. A green message confirms the profile was saved."},
    {"id": "06_flats_blocks", "text": "Two, Flats and Blocks: the blocks or wings with their floors and flats per floor, and each flat's number, area, and bedrooms. Flat areas drive the maintenance charge."},
    {"id": "07_member_config", "text": "Three, Member Configuration: how many family members each flat may register, tenant agreement expiry reminders, the approval workflow for new members, and which documents residents must submit."},
    {"id": "08_billing_rules", "text": "Four, Billing Rules: how maintenance is calculated, for example per square foot, the fixed charges such as sinking and repair funds, how water is billed, and how shared expenses are split."},
    {"id": "09_billing_save", "text": "Click Save Changes. The new rules apply to the next bills you generate."},
    {"id": "10_late_fee", "text": "Five, Late Fee and Penalties: the monthly due date, the grace period, a fixed or percentage late fee, interest on arrears, and a maximum penalty cap. Save to apply."},
    {"id": "11_accounting", "text": "Six, Accounting Settings: create financial years with their start and end dates, and lock a closed year so its entries cannot be changed."},
    {"id": "12_payment_gateway", "text": "Seven, Payment Gateway: connect an online payment provider with its API keys, map the society bank account, and set any convenience fee."},
    {"id": "13_notifications", "text": "Eight, Notifications: set up the SMS provider, WhatsApp, and email, and the schedule for bill reminders and other messages to residents."},
    {"id": "14_roles", "text": "Nine, Roles and Permissions: create roles such as treasurer or secretary, and assign them to committee members, so each person sees only what they need."},
    {"id": "15_complaints", "text": "Ten, Complaints and Helpdesk: complaint categories, the time allowed to resolve each kind, and escalation rules when a complaint is overdue."},
    {"id": "16_assets", "text": "Eleven, Assets and Vendors: a register of society assets such as lifts, pumps, and generators, and the vendors who service them."},
    {"id": "17_legal", "text": "Twelve, Legal and Compliance: upload your bye laws, record important dates such as the annual general meeting, and set reminders."},
    {"id": "18_data_security", "text": "Thirteen, Data and Security: take a backup, load the demo data, download onboarding templates, and bulk import flats and members from a spreadsheet."},
    {"id": "19_multi_society", "text": "Fourteen, Multi Society Mode: for people linked to more than one society, search for societies, handle membership requests, and approve them as an administrator."},
    {"id": "20_visitor_brands", "text": "Fifteen, Visitor Brands: add the delivery and service brands that security guards can tap at the gate for a quick visitor entry."},
    {"id": "21_staff_registry", "text": "Sixteen, Staff Registry: register security guards, housekeeping staff, and maids or drivers who work for particular flats, with their mobile and vehicle numbers."},
    {"id": "22_outro", "text": "That covers all of Settings. That is the end of this training series."},
]

SUBMENU_STEPS = [
    ("Flats & Blocks", "06_flats_blocks", "2 / 16 • Flats & Blocks", "Blocks, floors, flats, areas"),
    ("Member Configuration", "07_member_config", "3 / 16 • Member Configuration", "Family limits, approvals, documents"),
    ("Billing Rules", "08_billing_rules", "4 / 16 • Billing Rules", "Maintenance, funds, water, shared expenses"),
    ("Late Fee & Penalties", "10_late_fee", "5 / 16 • Late Fee & Penalties", "Due date, grace, fee, interest, cap"),
    ("Accounting Settings", "11_accounting", "6 / 16 • Accounting Settings", "Financial years & year lock"),
    ("Payment Gateway", "12_payment_gateway", "7 / 16 • Payment Gateway", "Provider, keys, bank, convenience fee"),
    ("Notifications", "13_notifications", "8 / 16 • Notifications", "SMS • WhatsApp • Email • Schedule"),
    ("Roles & Permissions", "14_roles", "9 / 16 • Roles & Permissions", "Create and assign roles"),
    ("Complaints & Helpdesk", "15_complaints", "10 / 16 • Complaints & Helpdesk", "Categories • SLA • Escalation"),
    ("Assets & Vendors", "16_assets", "11 / 16 • Assets & Vendors", "Asset register & vendors"),
    ("Legal & Compliance", "17_legal", "12 / 16 • Legal & Compliance", "Bye-laws • Dates • Reminders"),
    ("Data & Security", "18_data_security", "13 / 16 • Data & Security", "Backup • Demo data • Bulk import"),
    ("Multi-Society Mode", "19_multi_society", "14 / 16 • Multi-Society Mode", "Search, join & approve"),
    ("Visitor Brands", "20_visitor_brands", "15 / 16 • Visitor Brands", "One-tap gate entries"),
    ("Staff Registry", "21_staff_registry", "16 / 16 • Staff Registry", "Guards, housekeeping, flat helpers"),
]

SAVES = {
    "Billing Rules": ("09_billing_save", "Billing rules saved successfully"),
}


async def save_and_check(page, timeline, success_text: str, title: str, sub: str, clip) -> None:
    btn = page.locator('button.settings-save-btn[type="submit"]').first
    require(await btn.count() > 0, f"Save button for {title}")
    if clip is not None:
        await timeline.highlight_and_narrate(page, btn, title, sub, clip, click_after=True, extra_pause=0.2)
    else:
        await timeline.glide_to(page, btn)
        await btn.click()
    msg = page.locator(f"text={success_text}").first
    try:
        await msg.wait_for(state="visible", timeout=8000)
    except Exception as exc:
        raise SystemExit(f"Recording step failed: '{success_text}' not shown") from exc
    await msg.scroll_into_view_if_needed()
    await page.wait_for_timeout(1500)


async def run() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/3] Synthesizing voiceover for Settings...")
    clips = synthesize_clips("15_settings_v3", SCRIPT_LINES, AUDIO_DIR, speed=0.96)
    timeline = ManualTimeline()

    print("[2/3] Recording Settings walkthrough...")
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

        await timeline.narrate_banner(page, "Settings", "Sixteen sections to configure your society", clips["01_intro"])

        settings_tile = page.locator(".dashboard-quick-tile").filter(
            has=page.locator('.dashboard-quick-tile-label:text-is("Settings")')
        ).first
        await timeline.highlight_and_narrate(page, settings_tile, "Open Settings", "Dashboard → Settings", clips["02_open_settings"], click_after=True)
        await page.wait_for_selector(".settings-nav-item", timeout=20000)
        await page.wait_for_timeout(1200)

        sidebar = page.locator(".settings-sidebar, .settings-nav").first
        require(await sidebar.count() > 0, "settings sidebar")
        await timeline.highlight_and_narrate(page, sidebar, "Settings Sections", "Sixteen sections", clips["03_sidebar"])

        sp_tab = page.locator(".settings-nav-item", has_text="Society Profile").first
        await timeline.highlight_and_narrate(page, sp_tab, "1 / 16 • Society Profile", "Identity, address, bank, financial year", clips["04_society_profile"], click_after=True)
        await page.wait_for_timeout(800)
        await save_and_check(page, timeline, "Society profile saved successfully", "Save Changes", "Green message = saved", clips["05_society_save"])

        for tab_label, clip_id, title, sub in SUBMENU_STEPS:
            tab_btn = page.locator(".settings-nav-item", has_text=tab_label).first
            require(await tab_btn.count() > 0, f"settings tab {tab_label}")
            await timeline.highlight_and_narrate(page, tab_btn, title, sub, clips[clip_id], click_after=True)
            await page.wait_for_timeout(800)
            header = page.locator(".settings-tab-title").first
            if await header.count() > 0:
                await timeline.glide_to(page, header)
                await page.wait_for_timeout(400)
            if tab_label in SAVES:
                save_clip, success = SAVES[tab_label]
                await save_and_check(page, timeline, success, "Save Changes", "Applies to the next bills", clips[save_clip])
            if tab_label == "Late Fee & Penalties":
                await save_and_check(page, timeline, "Late fee & penalties configuration saved successfully", "", "", None)

        await timeline.narrate_banner(page, "End of the series", "GruhaMitra training", clips["22_outro"], extra_pause=0.8)
        await timeline.clear_overlay(page)
        await page.wait_for_timeout(600)

        video = page.video
        await context.close()
        await browser.close()
        raw_webm = Path(await video.path())

    output_mp4 = OUT_DIR / "15_settings_module.mp4"
    print(f"[3/3] Muxing voiceover -> {output_mp4} ...")
    transcode_and_mux(raw_webm, timeline.events, output_mp4, start_offset=timeline.start_offset)
    print(f"DONE: {output_mp4}")


if __name__ == "__main__":
    asyncio.run(run())
