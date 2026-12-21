"""Daily picks: three papers a day for readers (Today page, daily feed) and, later, social posts.

Rules, chosen so the account earns trust rather than volume:
  * only papers confirmed in scope (decision "accept") with enough facts for a letter grade (never "?");
  * a paper is picked at most once, ever;
  * new papers first (seen in the last 7 days), best score first, then the best of the backlog;
  * one paper per strategy family per day when possible, so a day is never three momentum papers;
  * fewer than three when fewer qualify: no filler.
Picks are made once per day by the nightly job and stored in catalog/daily_picks.json, so the page, the feed and
any post all show the same three papers.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from leptokurtic.metrics import display_grade

PICKS_FILE = "daily_picks.json"
PER_DAY = 3
RECENT_DAYS = 7
X_LIMIT = 280            # X counts every link as 23 characters
BLUESKY_LIMIT = 300      # Bluesky counts the full text, links included


def load(catalog_dir: str | Path) -> dict[str, list[str]]:
    f = Path(catalog_dir) / PICKS_FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save(catalog_dir: str | Path, picks: dict[str, list[str]]) -> None:
    (Path(catalog_dir) / PICKS_FILE).write_text(json.dumps(dict(sorted(picks.items())), indent=1) + "\n",
                                                encoding="utf-8")


def _resolve(catalog_dir: Path, ids: list[str]) -> list[str]:
    """Follow merges, so a pick still points at the kept card after duplicates are merged."""
    f = catalog_dir / "merged.json"
    merged = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return [merged.get(i, i) for i in ids]


def eligible(d: dict) -> bool:
    s = d["score"]
    return d["triage"]["decision"] == "accept" and display_grade(s["grade"], s.get("coverage", 0)) != "NI"


def choose(cards: list[dict], already: set[str], day: date, n: int = PER_DAY) -> list[str]:
    """The day's picks from card dicts (public_dict shape)."""
    def seen(d: dict) -> date:
        try:
            return date.fromisoformat(str(d.get("first_seen", ""))[:10])
        except ValueError:
            return date.min

    pool = [d for d in cards if eligible(d) and d["id"] not in already]
    recent = day - timedelta(days=RECENT_DAYS)
    pool.sort(key=lambda d: (seen(d) >= recent, d["score"]["total"]), reverse=True)
    chosen: list[dict] = []
    used: set[str] = set()
    for d in pool:                                   # first pass: one per primary family
        fam = (d["extraction"].get("families") or ["other"])[0]
        if fam not in used:
            chosen.append(d)
            used.add(fam)
        if len(chosen) == n:
            break
    for d in pool:                                   # second pass: fill if families ran out
        if len(chosen) == n:
            break
        if d not in chosen:
            chosen.append(d)
    return [d["id"] for d in chosen]


def ensure_day(catalog_dir: str | Path, cards: list[dict], day: date) -> list[str]:
    """Make (once) and store the picks for `day`; later calls return the stored picks."""
    catalog_dir = Path(catalog_dir)
    picks = load(catalog_dir)
    key = day.isoformat()
    if key not in picks:
        already = set(_resolve(catalog_dir, [i for ids in picks.values() for i in ids]))
        picks[key] = choose(cards, already, day)
        save(catalog_dir, picks)
    return picks[key]


def recent_days(catalog_dir: str | Path, cards: list[dict], limit: int = 30) -> list[dict]:
    """Newest first: [{"date": date, "papers": [card dict, ...]}], skipping papers no longer in the catalog."""
    catalog_dir = Path(catalog_dir)
    live = {d["id"]: d for d in cards}
    out = []
    for key, ids in sorted(load(catalog_dir).items(), reverse=True)[:limit]:
        papers = [live[i] for i in _resolve(catalog_dir, ids) if i in live]
        if papers:
            out.append({"date": date.fromisoformat(key), "papers": papers})
    return out


def _short(title: str, n: int) -> str:
    """Shorten at a word boundary; a subtitle after ':' is the first thing to go."""
    title = " ".join(title.split())
    if len(title) <= n:
        return title
    head = title.split(":")[0]
    if 12 <= len(head) <= n:
        return head
    cut = title[: n - 1]
    cut = cut[: cut.rfind(" ")] if " " in cut[n // 2:] else cut
    return cut.rstrip(" ,:;-") + "…"


def post_text(day: date, papers: list[dict], url: str, limit: int = X_LIMIT, link_len: int | None = 23) -> str:
    """One post for the day (X or Bluesky). `link_len` = how the platform counts the link (X: 23; Bluesky: None
    means the full URL counts). Titles are shortened until the post fits."""
    head = f"{len(papers)} research papers for {day:%b} {day.day}, graded for credibility:"
    tail = f"Plain-English notes + runnable Python: {url}\nEducational research, not advice."
    tail_len = len(tail) - len(url) + (link_len if link_len is not None else len(url))
    for width in range(120, 19, -2):
        lines = [f"{i}) {_short(d['paper']['title'], width)} ({d['score']['grade']})"
                 for i, d in enumerate(papers, 1)]
        body = "\n".join([head, *lines])
        if len(body) + 2 + tail_len <= limit:
            return body + "\n\n" + tail
    return head + "\n\n" + tail
