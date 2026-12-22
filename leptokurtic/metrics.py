"""Activity log: what the pipeline did, day by day and paper by paper, as spreadsheets (CSV).

catalog/metrics/daily.csv
    One row per day: catalog totals (papers, scope decisions, grades, full texts read, code found,
    verdicts...) and that day's activity (added, rejected, merged, upgraded...). Opens in Excel or
    Google Sheets. Written by `lepto metrics` and automatically at the end of each daily run.

catalog/metrics/events-YYYY-MM.csv
    One row per action on one paper, as it happens: added, rejected (with the reason), duplicate_merged,
    fulltext_read, fulltext_unavailable, fulltext_added (your own PDF), code_found, verdict,
    grade_changed, removed_out_of_scope, facts_verified. Monthly files keep each one small.

Both files are plain UTF-8 CSV with a header row, so they diff cleanly in Git and anyone can download them.
"""

from __future__ import annotations

import csv
import json
import os
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from leptokurtic.schema import StrategyCard

EVENT_FIELDS = ["date", "time_utc", "event", "card_id", "key", "title", "source", "scope", "grade",
                "score", "coverage", "detail"]

EVENTS = {   # event name -> plain-English meaning (shown on the Activity page)
    "added": "New paper accepted into the catalog (or held for a scope check) and scored",
    "rejected": "Paper read and set aside, with the reason (out of scope, not a strategy study...)",
    "duplicate_merged": "Same paper found twice (e.g. preprint and journal version) and merged into one card",
    "facts_corrected": "A fact on a card was re-read after the fact extractor was fixed (the card says which)",
    "fulltext_read": "A legal open-access full text was read and the card re-scored from it",
    "fulltext_unavailable": "Looked for a free legal full text and found none yet",
    "fulltext_added": "Full text added from a PDF you are licensed to read (the PDF itself is never stored)",
    "code_found": "Public code on GitHub that cites the paper was found",
    "code_generated": "Python code was written from the paper's facts and passed the look-ahead and safety checks",
    "code_rejected": "Code written from the paper failed the look-ahead or safety checks and was discarded",
    "verdict": "The validation harness gave an APPROVE / CONDITIONAL / REJECT verdict",
    "grade_changed": "The credibility grade changed after a rescore",
    "removed_out_of_scope": "A card was removed after the scope rules were tightened",
    "facts_verified": "An author or reader confirmed facts with quotes (Submit facts form)",
}

NI_COVERAGE = 0.5   # below this share of checkable facts a card shows "Not enough info" instead of a letter


def metrics_dir(root: str | Path) -> Path:
    d = Path(root) / "metrics"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _now() -> datetime:
    return datetime.now(timezone.utc)


def log_event(root: str | Path, event: str, card: StrategyCard | None = None, **kw) -> None:
    """Append one row to this month's events file. Never raises: logging must not break the pipeline."""
    try:
        now = _now()
        row = {"date": now.date().isoformat(), "time_utc": now.strftime("%H:%M:%S"), "event": event}
        if card is not None:
            row.update(card_id=card.id, key=card.key, title=card.paper.title[:160], source=card.paper.source.value,
                       scope=card.triage.decision.value, grade=display_grade(card.score.grade, card.score.coverage),
                       score=card.score.total, coverage=card.score.coverage)
        for k, v in kw.items():
            if k in EVENT_FIELDS and v is not None:
                row[k] = str(v)[:300] if k in ("title", "detail") else v
        path = metrics_dir(root) / f"events-{now:%Y-%m}.csv"
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=EVENT_FIELDS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerow(row)
    except Exception as e:  # pragma: no cover - disk full, read-only checkout...
        print(f"  (activity log not written: {e})")


def display_grade(grade: str, coverage: float) -> str:
    """The grade a reader sees: the letter, or 'NI' (not enough info) when under half the facts are known."""
    return grade if coverage >= NI_COVERAGE else "NI"


# ---------------------------------------------------------------------------------------------- daily

DAILY_FIELDS = [
    "date", "papers_total", "accepted", "scope_check", "rejected_total", "merged_total",
    "graded", "not_enough_info", "grade_A", "grade_B", "grade_C", "grade_D", "grade_E", "avg_coverage_pct",
    "from_arxiv", "from_openalex", "fulltext_read_total", "code_found_total", "verified_total",
    "verdicts_total", "approve", "conditional", "reject",
    "today_added", "today_rejected", "today_duplicates", "today_fulltext_read", "today_fulltext_added",
    "today_code_found", "today_grade_changes", "today_verdicts", "today_removed", "note",
]


def snapshot(root: str | Path) -> dict:
    """Totals across the catalog right now (reads the card files directly; no network)."""
    root = Path(root)
    cards = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((root / "cards").glob("*.json"))]
    rej = root / "rejected.jsonl"
    merged = root / "merged.json"
    disp = Counter(display_grade(c["score"]["grade"], c["score"]["coverage"]) for c in cards)
    letters = Counter(c["score"]["grade"] for c in cards if c["score"]["coverage"] >= NI_COVERAGE)
    verdicts = Counter((c.get("replication") or {}).get("verdict") for c in cards if c.get("replication"))
    code = sum(1 for c in cards if (c["extraction"].get("code_url") or {}).get("value")
               or (c.get("verification") or {}).get("code_candidates"))
    n = len(cards)
    return {
        "papers_total": n,
        "accepted": sum(c["triage"]["decision"] == "accept" for c in cards),
        "scope_check": sum(c["triage"]["decision"] == "review" for c in cards),
        "rejected_total": sum(1 for line in rej.read_text(encoding="utf-8").splitlines() if line.strip())
        if rej.exists() else 0,
        "merged_total": len(json.loads(merged.read_text(encoding="utf-8"))) if merged.exists() else 0,
        "graded": n - disp.get("NI", 0), "not_enough_info": disp.get("NI", 0),
        **{f"grade_{g}": letters.get(g, 0) for g in "ABCDE"},
        "avg_coverage_pct": round(100 * sum(c["score"]["coverage"] for c in cards) / n, 1) if n else 0,
        "from_arxiv": sum(c["paper"]["source"] == "arxiv" for c in cards),
        "from_openalex": sum(c["paper"]["source"] == "openalex" for c in cards),
        "fulltext_read_total": sum(1 for c in cards if c.get("fulltext")),
        "code_found_total": code,
        "verified_total": sum(1 for c in cards if (c.get("verification") or {}).get("status")),
        "verdicts_total": sum(verdicts.values()),
        "approve": verdicts.get("APPROVE", 0), "conditional": verdicts.get("CONDITIONAL", 0),
        "reject": verdicts.get("REJECT", 0),
    }


def todays_activity(root: str | Path, day: date) -> dict:
    path = metrics_dir(root) / f"events-{day:%Y-%m}.csv"
    ev: Counter = Counter()
    if path.exists():
        with path.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if r["date"] == day.isoformat():
                    ev[r["event"]] += 1
    # Added/rejected come from the records themselves (card first_seen dates, rejected.jsonl dates), which are
    # complete even for runs before this log existed; the events file supplies everything else.
    root = Path(root)
    added = sum(1 for f in (root / "cards").glob("*.json")
                if json.loads(f.read_text(encoding="utf-8")).get("first_seen") == day.isoformat())
    rej = root / "rejected.jsonl"
    rejected = sum(1 for line in rej.read_text(encoding="utf-8").splitlines()
                   if line.strip() and json.loads(line).get("date") == day.isoformat()) if rej.exists() else 0
    return {"today_added": max(added, ev["added"]), "today_rejected": max(rejected, ev["rejected"]),
            "today_duplicates": ev["duplicate_merged"],
            "today_fulltext_read": ev["fulltext_read"], "today_fulltext_added": ev["fulltext_added"],
            "today_code_found": ev["code_found"], "today_grade_changes": ev["grade_changed"],
            "today_verdicts": ev["verdict"], "today_removed": ev["removed_out_of_scope"]}


def read_daily(root: str | Path) -> list[dict]:
    path = metrics_dir(root) / "daily.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_daily(root: str | Path, rows: list[dict]) -> Path:
    path = metrics_dir(root) / "daily.csv"
    rows = sorted(rows, key=lambda r: r["date"])
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=DAILY_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return path


def record_day(root: str | Path, day: date | None = None, note: str = "") -> dict:
    """Write (or replace) today's row in daily.csv. Safe to run several times a day."""
    day = day or _now().date()
    row = {"date": day.isoformat(), **snapshot(root), **todays_activity(root, day), "note": note}
    rows = [r for r in read_daily(root) if r["date"] != row["date"]] + [row]
    write_daily(root, rows)
    return row


def in_daily_run() -> bool:
    """True inside the scheduled/manual 'Daily refresh' GitHub workflow (not CI, not Cloudflare, not locally)."""
    return os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("GITHUB_WORKFLOW") == "Daily refresh"


def backfill_from_git(root: str | Path, repo_dir: str | Path = ".") -> int:
    """One-off: rebuild past daily rows from the bot's commit messages ("daily refresh DATE: cards: N rejected: M
    grades: {...}"). Only totals are known for those days; activity columns stay blank. Returns rows added."""
    import ast
    import re
    import subprocess

    out = subprocess.run(["git", "-C", str(repo_dir), "log", "--reverse", "--format=%s"], capture_output=True,
                         text=True, check=True).stdout
    by_day: dict[str, dict] = {}
    for line in out.splitlines():
        m = re.match(r"daily refresh (\d{4}-\d{2}-\d{2}):\s+cards: (\d+) rejected: (\d+) grades: (\{.*\})", line)
        if not m:
            continue
        grades = ast.literal_eval(m.group(4))
        by_day[m.group(1)] = {"date": m.group(1), "papers_total": m.group(2), "rejected_total": m.group(3),
                              **{f"grade_{g}": grades.get(g, 0) for g in "ABCDE"},
                              "note": "backfilled from the daily commit message (totals only; letters counted "
                                      "before the Not-enough-info rule)"}
    have = {r["date"] for r in read_daily(root)}
    new = [r for d, r in by_day.items() if d not in have]
    write_daily(root, read_daily(root) + new)
    return len(new)
