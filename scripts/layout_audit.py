"""Layout audit: find pages that scroll sideways (content wider than the screen).

Usage:  python scripts/layout_audit.py [site_dir]
Checks every top-level page plus a sample of paper, review and glossary pages at
1440, 1024, 768 and 390 px wide. Exit code 1 if any page overflows.
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import random
import sys
import threading
from pathlib import Path

WIDTHS = (1440, 1024, 768, 390)
JS = """() => { const W = document.documentElement.clientWidth;
  if (document.documentElement.scrollWidth <= W + 1) return null;
  let worst = null;
  for (const e of document.querySelectorAll('body *')) { const b = e.getBoundingClientRect();
    if (b.right > W + 1 && b.width > 0 && (!worst || b.right > worst[1])) worst = [e.tagName + '.' + e.className, Math.round(b.right)]; }
  return [document.documentElement.scrollWidth, worst]; }"""


def pick_pages(site: Path) -> list[str]:
    rnd = random.Random(1)
    rel = lambda ps: sorted(str(p.relative_to(site)) for p in ps)  # noqa: E731
    out = rel(site.glob("*.html"))
    for sub, n in (("paper", 40), ("review", 8), ("glossary", 7)):
        files = rel((site / sub).glob("*.html"))
        out += rnd.sample(files, min(n, len(files)))
    return out


async def run(site: Path) -> int:
    from playwright.async_api import async_playwright
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):  # keep the report readable
            pass

    handler = functools.partial(Quiet, directory=str(site))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/"
    pages, bad = pick_pages(site), 0
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        for w in WIDTHS:
            page = await browser.new_page(viewport={"width": w, "height": 900})
            for path in pages:
                await page.goto(base + path)
                r = await page.evaluate(JS)
                if r:
                    bad += 1
                    print(f"{w}px  {path}: page is {r[0]}px wide; widest element {r[1]}")
            await page.close()
        await browser.close()
    srv.shutdown()
    print(f"Checked {len(pages)} pages at {len(WIDTHS)} widths. {bad} overflow problem(s).")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run(Path(sys.argv[1] if len(sys.argv) > 1 else "site"))))
