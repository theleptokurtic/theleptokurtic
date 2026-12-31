"""Colour-contrast audit for the built site (WCAG 2.1 AA), in light AND dark mode.

    pip install playwright && python -m playwright install chromium
    lepto build-site --out site --no-search
    python scripts/contrast_audit.py site          # exit code 1 if any text is too faint

Checks every visible piece of text on one page of each kind (home, guides, glossary, a paper with
key terms, a review...): text colour against the real background behind it, including semi-
transparent layers and every colour stop of a gradient (worst stop wins). Normal text needs 4.5:1,
large text (24px+, or 18.7px+ bold) 3:1. Then it repeats the check with links and buttons hovered
and keyboard-focused, and with the glossary search drop-down open. Collapsed <details> are opened
first so hidden content is checked too.
"""

from __future__ import annotations

import asyncio
import functools
import http.server
import sys
import threading
from collections import defaultdict
from pathlib import Path

PAGE_JS = r"""
() => {
  const parse = c => { const m = c && c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); };
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
  const over = (t, b) => [0, 1, 2].map(i => t[i] * t[3] + b[i] * (1 - t[3])).concat([1]);
  function background(el) {
    const layers = [];
    for (let n = el; n; n = n.parentElement) {
      const cs = getComputedStyle(n), bi = cs.backgroundImage;
      if (bi && bi.includes('gradient')) {
        const stops = (bi.match(/rgba?\([^)]+\)/g) || []).map(parse).filter(c => c && c[3] >= .5);
        if (stops.length) return {stops};
      }
      const c = parse(cs.backgroundColor);
      if (c && c[3] > 0) { layers.push(c); if (c[3] >= .99) break; }
    }
    let bg = layers.length && layers[layers.length - 1][3] >= .99 ? layers.pop() : [255, 255, 255, 1];
    for (let i = layers.length - 1; i >= 0; i--) bg = over(layers[i], bg);
    return {stops: [bg]};
  }
  const root = window.__auditRoot || document.body, out = [], seen = new Set();
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const t = w.currentNode, el = t.parentElement;
    if (!t.textContent.trim() || !el || seen.has(el)) continue; seen.add(el);
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    if (cs.visibility === 'hidden' || cs.display === 'none' || !r.width || !r.height) continue;
    if (el.closest('.sr, [hidden], script, style, noscript, pre.code, .katex')) continue;
    const fg0 = parse(cs.color); if (!fg0) continue;
    let op = 1; for (let n = el; n; n = n.parentElement) op *= +getComputedStyle(n).opacity;
    if (op === 0) continue;
    const size = parseFloat(cs.fontSize), bold = parseInt(cs.fontWeight) >= 700;
    const need = size >= 24 || (size >= 18.66 && bold) ? 3 : 4.5;
    let worst = 99, wbg = null;
    for (const s of background(el).stops) {
      const bg = over(s, [255, 255, 255, 1]), fg = over([fg0[0], fg0[1], fg0[2], fg0[3] * op], bg), cr = ratio(fg, bg);
      if (cr < worst) { worst = cr; wbg = bg; }
    }
    if (worst < need) {
      const cn = typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).join('.') : '';
      out.push({sel: el.tagName.toLowerCase() + cn, text: t.textContent.trim().slice(0, 40), cr: +worst.toFixed(2), need,
                fg: cs.color, bg: 'rgb(' + wbg.slice(0, 3).map(Math.round).join(',') + ')'});
    }
  }
  return out;
}
"""

# (page, element to hover/focus); a page given as "paper:<needle>" means the first paper containing it
STATES = [
    ("index.html", ".nav-dock a"), ("index.html", ".nav-cta"), ("index.html", ".btn-primary"),
    ("index.html", ".btn-ghost"), ("research.html", ".result h3 a"), ("about.html", ".btn-line"),
    ("reviews.html", ".review h3 a"), ("resources.html", ".res-list a"),
    ("glossary/index.html", ".gl-card"), ("glossary/index.html", ".gl-letter"),
    ("glossary/m.html", ".az a"), ("glossary/m.html", ".gl-entry > summary"), ("glossary/m.html", ".gl-copy"),
    ("paper:class=\"kt", ".kt"), ("paper:btn-soft", ".btn-soft"), ("paper:code-actions", ".code-actions .btn"),
]


def pick_pages(site: Path) -> tuple[list[str], dict[str, str]]:
    pages = [p for p in ("index.html", "research.html", "start.html", "reviews.html", "methodology.html", "about.html",
                         "resources.html", "fulltext-wanted.html", "paper-to-python.html", "activity.html", "whats-new.html", "today.html", "costs.html", "screener.html", "backtest.html", "404.html",
                         "glossary/index.html",
                         "glossary/m.html", "glossary/new-in-research.html", "glossary/topic-risk.html")
             if (site / p).exists()]
    papers = sorted((site / "paper").glob("*.html"))
    found: dict[str, str] = {}
    for needle in ("kt kt-new", 'class="kt', "vpanel", "vbadge", "improve", "grade-ni", "grade grade-lg grade-A",
                   "grade grade-lg grade-B", "btn-soft", "code-actions"):
        for f in papers:
            if needle in f.read_text(encoding="utf-8"):
                found[needle] = f"paper/{f.name}"
                break
    pages += sorted(set(found.values()) - set(pages))
    reviews = sorted((site / "review").glob("*.html"))
    if reviews:
        pages.append(f"review/{reviews[0].name}")
    return pages, found


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # keep the report readable
        pass


def serve(site: Path) -> str:
    handler = functools.partial(_Quiet, directory=str(site))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}/"


async def run(site: Path) -> int:
    from playwright.async_api import async_playwright

    base = serve(site)
    pages, found = pick_pages(site)
    issues: dict[tuple, dict] = defaultdict(lambda: {"n": 0, "pages": set()})

    def note(scheme, where, f):
        k = (scheme, where, f["sel"], f["fg"], f["bg"])
        issues[k]["n"] += 1
        issues[k]["pages"].add(f.get("page", ""))
        issues[k]["f"] = f

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        for scheme in ("light", "dark"):
            ctx = await browser.new_context(viewport={"width": 1280, "height": 900}, color_scheme=scheme)
            pg = await ctx.new_page()

            async def open_page(path, pg=pg):
                await pg.goto(base + path)
                await pg.wait_for_timeout(200)
                await pg.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")

            for path in pages:
                await open_page(path)
                for f in await pg.evaluate(PAGE_JS):
                    note(scheme, "page", dict(f, page=path))

            for page, sel in STATES:
                path = found.get(page.split(":", 1)[1]) if page.startswith("paper:") else page
                if not path:
                    continue
                await open_page(path)
                el = pg.locator(sel).filter(visible=True).first
                if not await el.count():
                    continue
                for state in ("hover", "focus"):
                    if state == "hover":
                        await el.hover(timeout=5000)
                    else:
                        await pg.mouse.move(0, 0)
                        await el.focus()
                    await pg.wait_for_timeout(250)  # let transitions finish
                    await el.evaluate("e => { window.__auditRoot = e; }")
                    for f in await pg.evaluate(PAGE_JS):
                        note(scheme, state, dict(f, page=path))
                    await pg.evaluate("window.__auditRoot = null")

            if (site / "glossary/index.html").exists():
                await open_page("glossary/index.html")
                box = pg.locator(".gl-search input[type=search]")
                if await box.count():
                    await box.fill("sharpe")
                    await pg.wait_for_timeout(400)
                    await pg.keyboard.press("ArrowDown")
                    await pg.evaluate("window.__auditRoot = document.querySelector('.gl-results')")
                    for f in await pg.evaluate(PAGE_JS):
                        note(scheme, "search", dict(f, page="glossary/index.html"))
            await ctx.close()
        await browser.close()

    print(f"Checked {len(pages)} pages and {len(STATES)} interactive controls, light and dark.")
    for (scheme, where, sel, fg, bg), a in sorted(issues.items(), key=lambda kv: kv[1]["f"]["cr"]):
        f = a["f"]
        print(f"  FAIL [{scheme}/{where}] {f['cr']}:1 (needs {f['need']}:1)  {sel}  text {fg} on {bg}"
              f"  x{a['n']}  e.g. {f['text']!r} on {sorted(a['pages'])[0]}")
    print(f"{len(issues)} contrast problem(s).")
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run(Path(sys.argv[1] if len(sys.argv) > 1 else "site"))))
