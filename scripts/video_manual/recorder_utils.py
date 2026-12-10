"""Playwright visual cursor, spotlight highlight ring, and timed narration helpers."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from playwright.async_api import Locator, Page

from narrator import AudioClip

OVERLAY_INIT_JS = r"""
(() => {
  if (window.__manual_overlay_ready) return;
  window.__manual_overlay_ready = true;

  const ensure = () => {
    const root = document.body || document.documentElement;
    if (!root) return;

    if (!document.getElementById('manual-cursor-dot')) {
      const dot = document.createElement('div');
      dot.id = 'manual-cursor-dot';
      dot.style.cssText = [
        'position:fixed', 'z-index:2147483647', 'width:20px', 'height:20px',
        'margin:-10px 0 0 -10px', 'border-radius:50%',
        'background:rgba(234,88,12,0.92)',
        'box-shadow:0 0 0 3px rgba(255,255,255,0.95),0 3px 10px rgba(0,0,0,0.35)',
        'pointer-events:none', 'left:-100px', 'top:-100px',
        'transition:transform .08s ease-out'
      ].join(';');
      root.appendChild(dot);
    }

    if (!document.getElementById('manual-spotlight-box')) {
      const box = document.createElement('div');
      box.id = 'manual-spotlight-box';
      box.style.cssText = [
        'position:fixed', 'z-index:2147483645', 'pointer-events:none',
        'border:3px solid #f97316', 'border-radius:12px',
        'box-shadow:0 0 0 4px rgba(249,115,22,0.28), 0 8px 24px rgba(249,115,22,0.25)',
        'background:rgba(249,115,22,0.06)',
        'display:none', 'transition:all 0.22s ease'
      ].join(';');
      root.appendChild(box);
    }

    if (!document.getElementById('manual-caption-pill')) {
      const pill = document.createElement('div');
      pill.id = 'manual-caption-pill';
      pill.style.cssText = [
        'position:fixed', 'z-index:2147483646', 'left:50%', 'bottom:22px',
        'transform:translateX(-50%)', 'pointer-events:none',
        'background:rgba(15,23,42,0.90)', 'color:#ffffff',
        'padding:10px 20px', 'border-radius:12px',
        'border:1px solid rgba(249,115,22,0.65)',
        'box-shadow:0 10px 30px rgba(0,0,0,0.32)',
        'font-family:system-ui,-apple-system,Segoe UI,sans-serif',
        'text-align:center', 'max-width:78vw', 'display:none'
      ].join(';');
      root.appendChild(pill);
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', ensure);
  } else {
    ensure();
  }

  document.addEventListener('mousemove', (e) => {
    const dot = document.getElementById('manual-cursor-dot');
    if (dot) {
      dot.style.left = e.clientX + 'px';
      dot.style.top = e.clientY + 'px';
    }
  }, true);

  document.addEventListener('mousedown', (e) => {
    const dot = document.getElementById('manual-cursor-dot');
    if (dot) dot.style.transform = 'scale(0.8)';
    const r = document.createElement('div');
    r.style.cssText = [
      'position:fixed', 'z-index:2147483646', 'pointer-events:none',
      `left:${e.clientX}px`, `top:${e.clientY}px`,
      'width:16px', 'height:16px', 'margin:-8px 0 0 -8px',
      'border-radius:50%', 'border:2.5px solid #f97316',
      'transform:scale(1)', 'opacity:0.95',
      'transition:transform .45s ease-out,opacity .45s ease-out'
    ].join(';');
    (document.body || document.documentElement).appendChild(r);
    requestAnimationFrame(() => {
      r.style.transform = 'scale(3.0)';
      r.style.opacity = '0';
    });
    setTimeout(() => r.remove(), 480);
  }, true);

  document.addEventListener('mouseup', () => {
    const dot = document.getElementById('manual-cursor-dot');
    if (dot) dot.style.transform = 'scale(1)';
  }, true);

  window.__manualHighlight = (rect, title, subtitle) => {
    ensure();
    const box = document.getElementById('manual-spotlight-box');
    const pill = document.getElementById('manual-caption-pill');
    if (box && rect) {
      const pad = 6;
      box.style.left = Math.max(0, rect.x - pad) + 'px';
      box.style.top = Math.max(0, rect.y - pad) + 'px';
      box.style.width = (rect.width + pad * 2) + 'px';
      box.style.height = (rect.height + pad * 2) + 'px';
      box.style.display = 'block';
    } else if (box) {
      box.style.display = 'none';
    }
    if (pill && title) {
      pill.innerHTML = `<div style="font-size:14px;font-weight:700;color:#fb923c;">${title}</div>`
        + (subtitle ? `<div style="font-size:13px;color:#e2e8f0;margin-top:2px;">${subtitle}</div>` : '');
      pill.style.display = 'block';
    }
  };

  window.__manualClearHighlight = () => {
    const box = document.getElementById('manual-spotlight-box');
    const pill = document.getElementById('manual-caption-pill');
    if (box) box.style.display = 'none';
    if (pill) pill.style.display = 'none';
  };
})();
"""


class ManualTimeline:
    """Tracks recording start time and keeps visual highlights synced to voiceover clips."""

    def __init__(self) -> None:
        self.t0 = time.monotonic()
        self.events: list[tuple[AudioClip, float]] = []
        self.start_offset = 0.0

    def reset_clock(self) -> None:
        self.t0 = time.monotonic()
        self.events.clear()
        self.start_offset = 0.0

    def mark_start(self) -> None:
        """Everything recorded before this moment (loading, login) is cut from the video."""
        self.start_offset = self.elapsed()

    def elapsed(self) -> float:
        return max(0.0, time.monotonic() - self.t0)

    async def glide_to(self, page: Page, locator: Locator) -> Optional[dict]:
        await locator.scroll_into_view_if_needed()
        await page.wait_for_timeout(150)
        box = await locator.bounding_box()
        if box:
            cx = box["x"] + box["width"] / 2
            cy = box["y"] + box["height"] / 2
            await page.mouse.move(cx, cy, steps=20)
        return box

    async def highlight_and_narrate(
        self,
        page: Page,
        locator: Locator,
        title: str,
        subtitle: str,
        clip: AudioClip,
        click_after: bool = False,
        extra_pause: float = 0.45,
    ) -> None:
        box = await self.glide_to(page, locator)
        await page.evaluate(
            "([rect, t, s]) => window.__manualHighlight && window.__manualHighlight(rect, t, s)",
            [box, title, subtitle],
        )
        start_sec = self.elapsed()
        self.events.append((clip, start_sec))
        wait_ms = max(900, int(round((clip.duration + extra_pause) * 1000)))
        await page.wait_for_timeout(wait_ms)
        if click_after:
            await locator.click()
            await page.wait_for_timeout(500)

    async def narrate_banner(
        self,
        page: Page,
        title: str,
        subtitle: str,
        clip: AudioClip,
        extra_pause: float = 0.45,
    ) -> None:
        await page.evaluate(
            "([t, s]) => window.__manualHighlight && window.__manualHighlight(null, t, s)",
            [title, subtitle],
        )
        start_sec = self.elapsed()
        self.events.append((clip, start_sec))
        wait_ms = max(900, int(round((clip.duration + extra_pause) * 1000)))
        await page.wait_for_timeout(wait_ms)

    async def clear_overlay(self, page: Page) -> None:
        await page.evaluate("() => window.__manualClearHighlight && window.__manualClearHighlight()")


async def login_off_camera(page: Page, app_url: str, email: str, password: str, timeline: "ManualTimeline") -> None:
    """Sign in, wait for the dashboard and mark the video start there (login is cut)."""
    await page.goto(app_url, wait_until="networkidle")
    await page.wait_for_selector('input[type="email"]', timeout=20000)
    await page.fill('input[type="email"]', email)
    await page.fill('input[type="password"]', password)
    await page.click('button[type="submit"]')
    await page.wait_for_selector(".dashboard-quick-actions", timeout=25000)
    await page.wait_for_timeout(1500)
    timeline.mark_start()


async def select_searchable(page: Page, label_text: str, term: str) -> Locator:
    """Pick the first match for `term` in a GruhaMitra SearchableSelect identified by its label.

    Raises if the field is missing, so a broken step fails loudly instead of being skipped.
    """
    group = page.locator(".settings-form-group").filter(
        has=page.locator("label", has_text=label_text)
    ).first
    await group.wait_for(state="visible", timeout=8000)
    trigger = group.locator("> div").first
    await trigger.scroll_into_view_if_needed()
    await trigger.click()
    search = group.locator("input").first
    await search.wait_for(state="visible", timeout=4000)
    await search.type(term, delay=60)
    await page.wait_for_timeout(350)
    await search.press("Enter")
    await page.wait_for_timeout(350)
    return group


def require(condition: bool, what: str) -> None:
    if not condition:
        raise SystemExit(f"Recording step failed: {what}")
