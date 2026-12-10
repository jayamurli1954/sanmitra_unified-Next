#!/usr/bin/env python3
"""
Video 04: Members directory.

On the demo society (after "Import Demo Data"): the toolbar, onboarding a new
resident into the vacant flat A-304, editing a resident inline, filtering and
searching, and bulk upload / move-out. Fails loudly if a step cannot be performed.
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
from recorder_utils import OVERLAY_INIT_JS, ManualTimeline, login_off_camera, require  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs" / "video_manual"
RAW_DIR = OUT_DIR / "_raw"
AUDIO_DIR = OUT_DIR / "_audio"

APP_URL = os.environ.get("GRUHAMITRA_URL", "http://localhost:3006/gruhamitra/login")
EMAIL = os.environ.get("GRUHAMITRA_EMAIL", "demo.admin@gruhamitra.sanmitratech.in")
PASSWORD = os.environ["GRUHAMITRA_PASSWORD"]  # set before running; never commit it

NEW_FLAT = "A-304"
NEW_NAME = "Vikram Rao"
EDIT_FLAT = "A-301"

SCRIPT_LINES = [
    {"id": "01_intro", "text": "This video covers the Members module: the directory of residents and how to add, update, and move them out."},
    {"id": "02_open_members", "text": "From the Dashboard, click Members."},
    {"id": "03_toolbar", "text": "The cards at the top count residents, owners, and tenants. Total Members counts every person living in the society, not just households. Below them are Add New Member, a CSV template, Bulk Upload, a status filter, and search."},
    {"id": "04_add_btn", "text": "Let us add the new owner of flat A three zero four. Click Add New Member."},
    {"id": "05_select_flat", "text": "Tap Select Flat. Each card shows the flat's area and bedrooms, and flats that already have a resident are marked Member Exists. Choose A three zero four, which is vacant."},
    {"id": "06_fill_details", "text": "Enter the full name, phone number, and email address, and choose Owner or Tenant."},
    {"id": "07_movein_occ", "text": "Set the move in date and the total number of occupants. The occupant count is used to share water charges. Then click Onboard Member."},
    {"id": "08_saved", "text": "The new resident now appears in the directory with the flat, contact details, occupants, and move in date. From next month, flat A three zero four is included in the bills."},
    {"id": "09_edit_row", "text": "To update a resident, click Edit on their row. Here a second person has moved into flat A three zero one, so we change the occupants from one to two and save."},
    {"id": "10_filter_search", "text": "Use the status filter to show active, inactive, or moved out residents, or search by flat number, name, or email."},
    {"id": "11_bulk_info", "text": "For a large society, download the CSV template, fill in all the flats and residents, and use Bulk Upload. When someone leaves, use Move Out instead of deleting them, so their billing history stays intact."},
    {"id": "12_outro", "text": "That covers the Members module. Next: configuring your society in Settings."},
]


async def run() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/3] Synthesizing voiceover for Video 04...")
    clips = synthesize_clips("04_members_v3", SCRIPT_LINES, AUDIO_DIR, speed=0.96)
    timeline = ManualTimeline()
    tag = f"{random.randint(100, 999)}"

    print("[2/3] Recording Members walkthrough...")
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

        await timeline.narrate_banner(page, "Video 04 • Members", "The resident directory", clips["01_intro"])

        members_tile = page.locator(".dashboard-quick-tile").filter(
            has=page.locator('.dashboard-quick-tile-label:text-is("Members")')
        ).first
        await timeline.highlight_and_narrate(page, members_tile, "Open Members", "Dashboard → Members", clips["02_open_members"], click_after=True)
        add_btn = page.locator("button", has_text="Add New Member").first
        await add_btn.wait_for(state="visible", timeout=25000)
        await page.wait_for_timeout(1500)

        cards = page.locator("text=Total Members").first.locator("xpath=ancestor::div[3]")
        await timeline.highlight_and_narrate(page, cards, "Summary & Toolbar", "Residents • Owners • Tenants • Tools", clips["03_toolbar"])
        await timeline.highlight_and_narrate(page, add_btn, "Add New Member", f"New owner for {NEW_FLAT}", clips["04_add_btn"], click_after=True)
        await page.wait_for_timeout(700)

        picker = page.locator("text=Tap to select a flat").first
        require(await picker.count() > 0, "flat picker")
        await picker.click()
        await page.wait_for_timeout(800)
        flat_card = page.locator("div", has=page.locator(f"text='Flat {NEW_FLAT}'")).last
        require(await flat_card.count() > 0, f"flat card {NEW_FLAT}")
        await flat_card.scroll_into_view_if_needed()
        await timeline.highlight_and_narrate(page, flat_card, "Step 1 • Select Flat", f"{NEW_FLAT} is vacant", clips["05_select_flat"], click_after=True)
        await page.wait_for_timeout(600)

        name_inp = page.locator('input[placeholder="Enter Full Name"]').first
        await name_inp.type(NEW_NAME, delay=60)
        await page.locator('input[type="tel"]').last.type(f"98451{tag}04", delay=50)
        await page.locator('input[type="email"]').last.type(f"vikram.rao{tag}@gruhamitra.sanmitratech.in", delay=30)
        await timeline.highlight_and_narrate(page, name_inp, "Step 2 • Resident Details", "Name, phone, email, Owner/Tenant", clips["06_fill_details"])

        await page.locator('input[type="date"]').last.fill("2026-12-01")
        occ = page.locator('input[type="number"]').last
        await occ.click(click_count=3)
        await occ.press("Control+A")
        await occ.type("3", delay=80)
        require(await occ.input_value() == "3", "occupants set to 3")
        submit = page.locator('button[type="submit"]', has_text="Onboard Member").first
        require(await submit.count() > 0, "Onboard Member button")
        await timeline.highlight_and_narrate(page, occ, "Step 3 • Move-In & Occupants", "Occupants share the water charges", clips["07_movein_occ"])
        await timeline.glide_to(page, submit)
        await submit.click()
        await page.wait_for_timeout(2000)

        new_row = page.locator("tbody tr", has_text=NEW_FLAT).first
        require(await new_row.count() > 0 and NEW_NAME in await new_row.inner_text(), f"{NEW_NAME} listed in {NEW_FLAT}")
        await timeline.highlight_and_narrate(page, new_row, "Resident Added", f"{NEW_NAME} • {NEW_FLAT}", clips["08_saved"])

        edit_row = page.locator("tbody tr", has_text=EDIT_FLAT).first
        edit_btn = edit_row.locator("button", has_text="Edit").first
        await timeline.highlight_and_narrate(page, edit_btn, f"Edit • {EDIT_FLAT}", "Occupants 1 → 2", clips["09_edit_row"], click_after=True, extra_pause=0.2)
        await page.wait_for_timeout(500)
        occ_inline = edit_row.locator('input[type="number"]').first
        require(await occ_inline.count() > 0, "inline occupants field")
        await occ_inline.click(click_count=3)
        await occ_inline.press("Control+A")
        await occ_inline.type("2", delay=120)
        require(await occ_inline.input_value() == "2", "occupants set to 2")
        await page.wait_for_timeout(500)
        await edit_row.locator("button").first.click()
        await page.wait_for_timeout(1500)
        require("Arjun Menon" in await edit_row.inner_text(), "A-301 row after save")

        status_sel = page.locator("select").filter(has=page.locator("option", has_text="Moved Out")).first
        search = page.locator('input[placeholder="Search members..."]').first
        await timeline.highlight_and_narrate(page, status_sel, "Filter & Search", "Status • flat • name • email", clips["10_filter_search"])
        await search.type("A-2", delay=120)
        await page.wait_for_timeout(1500)
        await search.fill("")
        await page.wait_for_timeout(600)

        bulk = page.locator("button", has_text="Bulk Upload").first
        await timeline.highlight_and_narrate(page, bulk, "Bulk Upload & Move Out", "CSV template → upload; Move Out keeps history", clips["11_bulk_info"])

        await timeline.narrate_banner(page, "Next • Settings", "Configuring your society", clips["12_outro"], extra_pause=0.8)
        await timeline.clear_overlay(page)
        await page.wait_for_timeout(600)

        video = page.video
        await context.close()
        await browser.close()
        raw_webm = Path(await video.path())

    output_mp4 = OUT_DIR / "04_members_module.mp4"
    print(f"[3/3] Muxing voiceover -> {output_mp4} ...")
    transcode_and_mux(raw_webm, timeline.events, output_mp4, start_offset=timeline.start_offset)
    print(f"DONE: {output_mp4}")


if __name__ == "__main__":
    asyncio.run(run())
