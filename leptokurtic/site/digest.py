"""Weekly "What's new" digest: one summary per week (Monday to Sunday), as a web page and an Atom feed.

The feed is how readers follow the site. They can use a feed reader, or an RSS-to-email service they choose
themselves (Blogtrottr, Feedrabbit...). The Leptokurtic never collects or stores an email address.
Only completed weeks go into the feed, so a reader who gets it by email receives one email per week.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from leptokurtic.metrics import display_grade

WEEKS_SHOWN = 8
TOP_N = 5


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _events(catalog_dir: Path) -> list[dict]:
    rows: list[dict] = []
    for f in sorted((catalog_dir / "metrics").glob("events-*.csv")):
        with f.open(encoding="utf-8", newline="") as fh:
            rows += list(csv.DictReader(fh))
    return rows


def weeks(cards: list[dict], catalog_dir: str | Path, today: date | None = None) -> list[dict]:
    """Newest first. Each week: dates, whether it is complete, counts, top new papers, verdicts, code written."""
    today = today or date.today()
    catalog_dir = Path(catalog_dir)
    live = {d["id"]: d for d in cards}
    by_week: dict[date, list[dict]] = {}
    for d in cards:
        try:
            seen = date.fromisoformat(str(d.get("first_seen", ""))[:10])
        except ValueError:
            continue
        by_week.setdefault(_monday(seen), []).append(d)
    ev_by_week: dict[date, list[dict]] = {}
    for e in _events(catalog_dir):
        try:
            ev_by_week.setdefault(_monday(date.fromisoformat(e["date"])), []).append(e)
        except (KeyError, ValueError):
            continue
    # Records kept before the event log existed (it started 2026-12-20): rejections and full-text reads carry
    # their own dates; code matches carry none, so those are counted in the first week.
    rej_by_week: Counter = Counter()
    rej = catalog_dir / "rejected.jsonl"
    if rej.exists():
        for line in rej.read_text(encoding="utf-8").splitlines():
            try:
                rej_by_week[_monday(date.fromisoformat(json.loads(line)["date"]))] += 1
            except (ValueError, KeyError, json.JSONDecodeError):
                continue
    ft_by_week: Counter = Counter()
    for d in cards:
        try:
            ft_by_week[_monday(date.fromisoformat(str((d.get("fulltext") or {}).get("added", ""))[:10]))] += 1
        except ValueError:
            continue
    logged_code = {e["card_id"] for evs in ev_by_week.values() for e in evs if e["event"] == "code_found"}
    unlogged_code = sum(1 for d in cards if d["id"] not in logged_code and (
        (d["extraction"].get("code_url") or {}).get("value") or (d.get("verification") or {}).get("code_candidates")))
    all_starts = sorted(set(by_week) | set(ev_by_week))
    first = all_starts[0] if all_starts else None
    starts = sorted(all_starts, reverse=True)[:WEEKS_SHOWN]
    out = []
    for start in starts:
        end = start + timedelta(days=6)
        new = by_week.get(start, [])
        evs = ev_by_week.get(start, [])
        kinds = Counter(e["event"] for e in evs)
        graded = [d for d in new if display_grade(d["score"]["grade"], d["score"].get("coverage", 0)) != "NI"
                  and d["triage"]["decision"] == "accept"]
        graded.sort(key=lambda d: d["score"]["total"], reverse=True)
        top = [{"id": d["id"], "title": d["paper"]["title"], "grade": d["score"]["grade"],
                "score": round(d["score"]["total"]), "families": d["extraction"].get("families", [])}
               for d in graded[:TOP_N]]
        feature = None
        if graded:
            f = graded[0]
            # the paper page's closing line points to "the notebook below"; here the notebook is a link away
            plain = [x.replace("The notebook below gives you", "The paper's page has") for x in f.get("plain", [])]
            feature = {"id": f["id"], "title": f["paper"]["title"], "plain": plain}

        def listed(kind: str, evs: list[dict] = evs) -> list[dict]:
            seen, rows = set(), []
            for e in evs:
                if e["event"] == kind and e["card_id"] not in seen:
                    seen.add(e["card_id"])
                    rows.append({"id": e["card_id"], "title": e["title"], "detail": e.get("detail", ""),
                                 "live": e["card_id"] in live})
            return rows

        out.append({
            "start": start, "end": end, "complete": end < today,
            "label": f"{start:%b} {start.day} – {end:%b} {end.day}, {end.year}"
                     + (" (launch week)" if start == first else ""),
            "added": len(new), "graded": len(graded),
            "set_aside": max(rej_by_week[start], kinds.get("rejected", 0) + kinds.get("removed_out_of_scope", 0)),
            "merged": kinds.get("duplicate_merged", 0),
            "fulltext": max(ft_by_week[start], kinds.get("fulltext_read", 0) + kinds.get("fulltext_added", 0)),
            "code_found": kinds.get("code_found", 0) + (unlogged_code if start == first else 0),
            "launch": start == first,
            "verdicts": listed("verdict"), "code_written": listed("code_generated"),
            "top": top, "feature": feature,
        })
    return out


def _entry_html(w: dict, base: str) -> str:
    """Self-contained HTML for one feed entry (feed readers and email services show it as is)."""
    p = [f"<p><b>{w['added']}</b> papers added ({w['graded']} graded), {w['set_aside']} set aside as out of scope, "
         f"{w['merged']} duplicates merged, {w['fulltext']} full texts read, {w['code_found']} matched to public "
         f"code.</p>"]
    if w["verdicts"]:
        p.append("<h3>New verdicts</h3><ul>" + "".join(
            f'<li><a href="{base}/paper/{v["id"]}.html">{escape(v["title"])}</a>: {escape(v["detail"])}</li>'
            for v in w["verdicts"]) + "</ul>")
    if w["code_written"]:
        p.append("<h3>New code from papers</h3><ul>" + "".join(
            f'<li><a href="{base}/paper/{v["id"]}.html">{escape(v["title"])}</a></li>'
            for v in w["code_written"]) + "</ul>")
    if w["top"]:
        p.append("<h3>Best-graded new papers</h3><ol>" + "".join(
            f'<li><a href="{base}/paper/{t["id"]}.html">{escape(t["title"])}</a> (grade {t["grade"]}, '
            f'{t["score"]}/100)</li>' for t in w["top"]) + "</ol>")
    if w["feature"]:
        f = w["feature"]
        p.append(f'<h3>Explained: <a href="{base}/paper/{f["id"]}.html">{escape(f["title"])}</a></h3>'
                 + "".join(f"<p>{escape(x)}</p>" for x in f["plain"]))
    p.append(f'<p><a href="{base}/whats-new.html">All weeks</a> · <a href="{base}/activity.html">Activity log</a>'
             "</p><p><small>Educational scientific research, not investment advice. Backtested results are "
             "hypothetical and designed with hindsight.</small></p>")
    return "".join(p)


def atom_feed(ws: list[dict], base: str, site_name: str) -> str:
    """Atom 1.0 feed of completed weeks only."""
    done = [w for w in ws if w["complete"]]
    updated = (f"{done[0]['end'].isoformat()}T23:59:59Z" if done
               else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    host = base.split("//", 1)[-1]
    entries = []
    for w in done:
        entries.append(
            "  <entry>\n"
            f"    <title>{escape(site_name)}: week of {escape(w['label'])}</title>\n"
            f'    <link rel="alternate" type="text/html" href="{base}/whats-new.html#w-{w["start"].isoformat()}"/>\n'
            f"    <id>tag:{host},{w['start'].isoformat()}:week</id>\n"
            f"    <updated>{w['end'].isoformat()}T23:59:59Z</updated>\n"
            f"    <summary>{w['added']} papers added, {len(w['verdicts'])} new verdicts.</summary>\n"
            f'    <content type="html">{escape(_entry_html(w, base))}</content>\n'
            "  </entry>\n")
    return ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">\n'
            f"  <title>{escape(site_name)}: what's new each week</title>\n"
            "  <subtitle>New trading-research papers, credibility grades and verdicts. Educational scientific "
            "research, not investment advice.</subtitle>\n"
            f'  <link rel="self" type="application/atom+xml" href="{base}/feed.xml"/>\n'
            f'  <link rel="alternate" type="text/html" href="{base}/whats-new.html"/>\n'
            f"  <id>{base}/feed.xml</id>\n  <updated>{updated}</updated>\n"
            f"  <author><name>{escape(site_name)}</name></author>\n" + "".join(entries) + "</feed>\n")


def daily_feed(days: list[dict], base: str, site_name: str) -> str:
    """Atom feed with one entry per day of picks (newest 30)."""
    host = base.split("//", 1)[-1]
    entries = []
    for day in days[:30]:
        dt = day["date"]
        items = "".join(
            f'<li><a href="{base}/paper/{d["id"]}.html">{escape(d["paper"]["title"])}</a> '
            f'(grade {d["score"]["grade"]}, {d["score"]["total"]:.0f}/100)'
            + (f"<br>{escape(d['plain'][0])}" if d.get("plain") else "") + "</li>"
            for d in day["papers"])
        html = (f"<ol>{items}</ol><p><a href=\"{base}/today.html\">Today's papers</a> · "
                f"<a href=\"{base}/whats-new.html\">Weekly summary</a></p><p><small>Educational scientific research, "
                "not investment advice.</small></p>")
        titles = "; ".join(d["paper"]["title"] for d in day["papers"])
        entries.append(
            "  <entry>\n"
            f"    <title>{escape(site_name)}: {len(day['papers'])} papers for {dt:%b} {dt.day}, {dt.year}</title>\n"
            f'    <link rel="alternate" type="text/html" href="{base}/today.html#d-{dt.isoformat()}"/>\n'
            f"    <id>tag:{host},{dt.isoformat()}:picks</id>\n"
            f"    <updated>{dt.isoformat()}T09:00:00Z</updated>\n"
            f"    <summary>{escape(titles[:300])}</summary>\n"
            f'    <content type="html">{escape(html)}</content>\n'
            "  </entry>\n")
    updated = (f"{days[0]['date'].isoformat()}T09:00:00Z" if days
               else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">\n'
            f"  <title>{escape(site_name)}: three papers a day</title>\n"
            "  <subtitle>Three trading-research papers a day, picked by credibility grade and variety. Educational "
            "scientific research, not investment advice.</subtitle>\n"
            f'  <link rel="self" type="application/atom+xml" href="{base}/daily.xml"/>\n'
            f'  <link rel="alternate" type="text/html" href="{base}/today.html"/>\n'
            f"  <id>{base}/daily.xml</id>\n  <updated>{updated}</updated>\n"
            f"  <author><name>{escape(site_name)}</name></author>\n" + "".join(entries) + "</feed>\n")
