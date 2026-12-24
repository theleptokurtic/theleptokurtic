"""Command line: `lepto <command>`.

  lepto discover [--source arxiv|openalex|all] [--limit N]   search, triage, extract, score
  lepto ingest FILE                                         same, from a saved arXiv XML or RawPaper JSON
  lepto reviews [--no-details] [--max-details N]            refresh Oxford Capital Strategies reviews
  lepto rescore                                             recompute scores after a rubric change
  lepto build-site [--out site]                             render the static website
  lepto codegen CARD_ID                                     paper -> code (LLM), gated by static checks
  lepto add-fulltext CARD_ID PDF                            re-assess a card from a licensed full-text PDF
  lepto check-strategy FILE                                 run the look-ahead / sandbox checks on a file
  lepto stats                                               print catalog counts
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

import yaml

from leptokurtic.catalog import Catalog
from leptokurtic.discover import arxiv, openalex
from leptokurtic.schema import RawPaper

ROOT = Path.cwd()


def _load_config(path: str) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _report(outcomes: Counter) -> None:
    print("  " + ", ".join(f"{k}: {v}" for k, v in sorted(outcomes.items())) if outcomes else "  nothing new")


def cmd_discover(a) -> int:
    cfg = _load_config(a.config)
    cat = Catalog(a.catalog)
    outcomes: Counter = Counter()
    attempted = 0
    if a.source in ("arxiv", "all"):
        c = cfg["arxiv"]
        for q in c["queries"]:
            attempted += 1
            print(f"[arxiv] {q}")
            try:
                for p in arxiv.search(q, max_results=a.limit or c["max_results_per_query"]):
                    if not cat.known(p.key):
                        outcomes[cat.ingest(p)[0]] += 1
            except Exception as e:  # one bad query or a source outage must not stop the daily run
                print(f"  ! skipped: {type(e).__name__}: {e}")
                outcomes["query_failed"] += 1
    if a.source in ("openalex", "all"):
        c = cfg["openalex"]
        for q in c["queries"]:
            fy = c.get("from_year")
            if isinstance(q, dict):                      # per-query overrides, e.g. {q: ..., from_year: 1950}
                q, fy = q["q"], q.get("from_year", fy)
            attempted += 1
            print(f"[openalex] {q}")
            try:
                for p in openalex.search(q, max_results=a.limit or c["max_results_per_query"], from_year=fy):
                    if not cat.known(p.key):
                        outcomes[cat.ingest(p)[0]] += 1
            except Exception as e:
                print(f"  ! skipped: {type(e).__name__}: {e}")
                outcomes["query_failed"] += 1
    src = cfg.get("openalex_sources") or {}
    if a.source in ("openalex", "all") and src:
        for kind, flt in (("journals", "primary_location.source.id:{id}"),
                          ("institutions", "authorships.institutions.id:{id}"),
                          ("affiliations", "raw_affiliation_strings.search:{text}")):
            for s in src.get(kind, []):
                attempted += 1
                print(f"[openalex:{kind}] {s['name']}")
                try:
                    for p in openalex.search(s.get("q"), max_results=a.limit or src.get("max_results", 100),
                                             from_year=s.get("from_year", src.get("from_year")),
                                             extra_filter=flt.format(**s), sort="publication_date:desc"):
                        if not cat.known(p.key):
                            outcomes[cat.ingest(p)[0]] += 1
                except Exception as e:
                    print(f"  ! skipped: {type(e).__name__}: {e}")
                    outcomes["query_failed"] += 1
    _report(outcomes)
    # Fail the run only if every query failed (e.g. no network); one source being down is not fatal.
    return 1 if attempted and outcomes["query_failed"] >= attempted else 0


def cmd_ingest(a) -> int:
    cat = Catalog(a.catalog)
    raw = Path(a.file).read_text(encoding="utf-8")
    if raw.lstrip().startswith("<"):
        papers, _ = arxiv.parse_feed(raw.encode())
    else:
        data = json.loads(raw)
        papers = [RawPaper.model_validate(d) for d in (data["papers"] if isinstance(data, dict) else data)]
    outcomes = Counter(cat.ingest(p)[0] for p in papers)
    _report(outcomes)
    return 0


def cmd_reviews(a) -> int:
    from leptokurtic.external import oxfordstrat

    out = Path(a.catalog) / "external" / "oxfordstrat.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    reviews = oxfordstrat.fetch_all(details=not a.no_details, max_details=a.max_details)
    ranked = oxfordstrat.rank(reviews)
    out.write_text(json.dumps([r.model_dump(mode="json") for r in ranked], indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"  {len(ranked)} reviews -> {out}")
    return 0


def cmd_rescore(a) -> int:
    print(f"  rescored {Catalog(a.catalog).rescore_all()} cards")
    return 0


def cmd_build_site(a) -> int:
    from leptokurtic import metrics
    from leptokurtic.site.build import build, run_pagefind

    if metrics.in_daily_run():
        # last step of the daily job before its commit: tidy duplicates and write today's activity-log row,
        # so both land in the same commit (the workflow file itself needs no change)
        pairs = Catalog(a.catalog).merge_duplicates(a.notebooks_dir)
        row = metrics.record_day(a.catalog)
        from datetime import date as _date

        from leptokurtic import picks
        today = picks.ensure_day(a.catalog, [c.public_dict() for c in Catalog(a.catalog).cards], _date.today())
        print(f"  today's picks: {', '.join(today) or 'none qualified'}")
        print(f"  activity log: {len(pairs)} duplicate(s) merged; today added {row['today_added']}, "
              f"rejected {row['today_rejected']}, full texts read {row['today_fulltext_read']}")
    n = build(catalog_dir=a.catalog, out_dir=a.out, base_url=a.base_url, repo=a.repo,
              notebooks_dir=a.notebooks_dir)
    print(f"  built {n} pages -> {a.out}")
    if not a.no_search:
        run_pagefind(a.out)
    return 0


def cmd_codegen(a) -> int:
    from leptokurtic.codegen import generate

    path = Path(a.catalog) / "cards" / f"{a.card_id}.json"
    if path.exists():
        card = json.loads(path.read_text(encoding="utf-8"))
    else:   # practitioner review id
        reviews = json.loads((Path(a.catalog) / "external" / "oxfordstrat.json").read_text(encoding="utf-8"))
        card = next((r for r in reviews if r["id"] == a.card_id), None)
        if card is None:
            print(f"  no card or review with id {a.card_id}")
            return 1
    if a.pdf:
        from leptokurtic.fulltext import pdf_text, strip_references

        card["fulltext_excerpt"] = " ".join(strip_references(pdf_text(a.pdf)[0]).split())[:20000]
    out, res = generate(card, out_dir=a.out)
    for e in res.errors:
        print("  ERROR  ", e)
    for w in res.warnings:
        print("  warning", w)
    print(f"  saved {out}" if out else "  rejected by static checks; nothing saved")
    return 0 if out else 2


def cmd_check(a) -> int:
    from leptokurtic.codegen import static_check

    res = static_check(Path(a.file).read_text(encoding="utf-8"))
    for e in res.errors:
        print("  ERROR  ", e)
    for w in res.warnings:
        print("  warning", w)
    print("  PASS" if res.ok else "  FAIL")
    return 0 if res.ok else 2


def cmd_fulltext(a) -> int:
    from leptokurtic.fulltext import add_fulltext

    cat = Catalog(a.catalog)
    jobs = [(a.card_id, a.pdf)] if a.pdf else [(f.stem, f) for f in sorted(Path(a.card_id).glob("*.pdf"))]
    for cid, pdf in jobs:
        try:
            r = add_fulltext(cat, cid, pdf)
            print(f"  {cid}: grade {r['grade']} ({r['score']:.0f}/100), coverage {r['coverage']:.0%}")
        except Exception as e:
            print(f"  {cid}: skipped ({e})")
    return 0


def cmd_fulltext_dir(a) -> int:
    from leptokurtic.fulltext import add_fulltext_dir
    from leptokurtic.metrics import display_grade

    log = add_fulltext_dir(Catalog(a.catalog), a.folder, dry_run=a.dry_run)
    for e in log:
        if e["status"] in ("added", "would add"):
            before = display_grade(e["before"], e["before_coverage"]).replace("NI", "not enough info")
            after = (f" -> {display_grade(e['after'], e['after_coverage']).replace('NI', 'not enough info')} "
                     f"({e['score']:.0f}/100)") if "after" in e else ""
            print(f"  {e['status']:9} {e['file']}  =  {e['id']}  [matched by {e['matched_by']}]  {before}{after}")
        else:
            print(f"  {e['status']:9} {e['file']}  {e.get('why', '')}")
    ok = sum(e.get("files", 1) for e in log if e["status"] == "added")
    total = sum(e.get("files", 1) for e in log)
    print(f"  {ok} of {total} PDF(s) added" + (" (dry run: nothing changed)" if a.dry_run else "")
          + ". The PDFs were only read, never copied or stored.")
    return 0


def cmd_oa(a) -> int:
    from leptokurtic import openaccess

    for e in openaccess.run(a.catalog, limit=a.limit):
        print("  " + json.dumps(e))
    return 0


def cmd_code(a) -> int:
    from leptokurtic import codefinder

    for e in codefinder.run(a.catalog, limit=a.limit):
        print("  " + json.dumps(e))
    return 0


def cmd_check_submission(a) -> int:
    from leptokurtic.submissions import parse_issue_form, report

    text, ok = report(parse_issue_form(Path(a.body_file).read_text(encoding="utf-8")), Catalog(a.catalog))
    print(text)
    return 0 if ok else 3


def cmd_apply_submission(a) -> int:
    from leptokurtic.submissions import apply, parse_issue_form

    r = apply(parse_issue_form(Path(a.body_file).read_text(encoding="utf-8")), Catalog(a.catalog), a.issue, a.user)
    print(json.dumps(r))
    return 0


def cmd_replicate(a) -> int:
    from leptokurtic import runner

    if a.card_id:
        path = Path(a.strategy) if a.strategy else runner.GENERATED / f"{a.card_id.replace('-', '_')}.py"
        if not path.exists() and not a.strategy:
            path = runner.GENERATED / f"{a.card_id}.py"
        r = runner.run_card(Catalog(a.catalog), a.card_id, path, a.label, a.ticker, n_sims=a.sims,
                            provider=a.provider)
        print(json.dumps(r))
        return 0
    from leptokurtic.lockbox import fold_verdicts

    for e in fold_verdicts(a.catalog):               # merged results of the locked job; runs no generated code
        print("  locked result: " + json.dumps(e))
    generate_code(a.catalog, a.generate)
    for e in runner.run_all(a.catalog, a.ticker, a.limit, provider=a.provider):
        print("  " + json.dumps(e))
    return 0


def generate_code(catalog_dir: str, limit: int) -> None:
    """Write code for the best eligible papers that have none yet (needs an AI key; skipped quietly without)."""
    from leptokurtic import codegen
    from leptokurtic.extract import llm

    if limit <= 0 or not llm.enabled():
        print("  code generation: off (no AI key set)" if limit > 0 else "  code generation: off")
        return
    cat = Catalog(catalog_dir)
    for c in codegen.candidates(cat, limit):
        try:
            out, res = codegen.generate(c.model_dump(mode="json"))
        except Exception as e:                       # network or provider error: try again another day
            print(f"  code generation failed for {c.id}: {type(e).__name__}: {str(e)[:150]}")
            continue
        detail = "; ".join(res.errors)[:300] if not out else f"saved {out.name}"
        if not out and codegen.TRUNCATED in res.errors:
            print(f"  cut off at the length limit, will retry: {c.id}")      # not recorded, so it is tried again
            continue
        codegen.record_attempt(catalog_dir, c.id, bool(out), detail)
        cat.event("code_generated" if out else "code_rejected", c, detail=detail)
        print(f"  {'generated' if out else 'rejected by checks'}: {c.id}  {detail}")


def cmd_lock(a) -> int:
    """The locked test job, one step per GitHub job. See leptokurtic/lockbox.py."""
    from leptokurtic import lockbox

    if a.step == "write":
        lockbox.write_batch(a.catalog, a.code, a.limit, a.card or None)
    elif a.step == "fetch":
        print("  " + json.dumps(lockbox.fetch_inputs(a.inputs, a.ticker, a.provider)))
    elif a.step == "run":
        lockbox.run_one_to_stdout(a.strategy, a.inputs, a.sims)
    elif a.step == "propose":
        print(lockbox.propose(a.catalog, a.code, a.results))
    return 0


def cmd_picks(a) -> int:
    """Show (and, with --make, store) a day's three papers, plus ready-to-post text for X and Bluesky."""
    from datetime import date as _date

    from leptokurtic import picks

    day = _date.fromisoformat(a.date) if a.date else _date.today()
    cards = [c.public_dict() for c in Catalog(a.catalog).cards]
    ids = picks.ensure_day(a.catalog, cards, day) if a.make else picks.load(a.catalog).get(day.isoformat(), [])
    live = {d["id"]: d for d in cards}
    papers = [live[i] for i in ids if i in live]
    if not papers:
        print(f"  no picks stored for {day} (use --make)")
        return 1
    for d in papers:
        print(f"  [{d['score']['grade']} {d['score']['total']:.0f}] {d['paper']['title']}  ({d['id']})")
    url = a.base_url.rstrip("/") + "/today.html"
    for name, limit, link_len in (("X", picks.X_LIMIT, 23), ("Bluesky", picks.BLUESKY_LIMIT, None)):
        text = picks.post_text(day, papers, url, limit, link_len)
        counted = len(text) - len(url) + link_len if link_len else len(text)
        print(f"\n--- {name} post ({counted} of {limit} characters as {name} counts them) ---\n{text}")
    return 0


def cmd_data_check(a) -> int:
    """Fetch a few bars to prove a data source works on this machine (prints no prices to share)."""
    from datetime import date, timedelta

    from leptokurtic.data.providers import OpenBBProvider, get_provider

    prov = OpenBBProvider(a.source) if a.provider == "openbb" else get_provider(a.provider)
    end = date.today()
    df = prov.daily_bars(a.symbol, end - timedelta(days=a.days), end)
    print(f"  OK  {getattr(prov, 'credit', prov.name)}  {a.symbol}: {len(df)} daily bars "
          f"{df.index[0].date()} .. {df.index[-1].date()}  columns={list(df.columns)}")
    gaps = int(df[["open", "high", "low", "close"]].isna().any(axis=1).sum())
    oc = df[["open", "close"]]
    bad = int(((df["high"] < oc.max(axis=1)) | (df["low"] > oc.min(axis=1))).sum())
    print(f"      missing rows: {gaps}   OHLC inconsistencies: {bad}   point-in-time: {prov.point_in_time}")
    return 0


def cmd_dedupe(a) -> int:
    pairs = Catalog(a.catalog).merge_duplicates(a.notebooks_dir)
    for old, new in pairs:
        print(f"  merged {old} -> {new}")
    print(f"  {len(pairs)} duplicate card(s) merged")
    return 0


def cmd_metrics(a) -> int:
    from leptokurtic import metrics

    if a.backfill:
        print(f"  backfilled {metrics.backfill_from_git(a.catalog)} day(s) from git history")
    row = metrics.record_day(a.catalog, note=a.note or "")
    print("  " + ", ".join(f"{k}={v}" for k, v in row.items() if v not in ("", None)))
    return 0


def cmd_retriage(a) -> int:
    print(json.dumps(Catalog(a.catalog).retriage_all()))
    return 0


def cmd_stats(a) -> int:
    cat = Catalog(a.catalog)
    from leptokurtic.metrics import display_grade

    grades = Counter(display_grade(c.score.grade, c.score.coverage) for c in cat.cards)
    print(f"  cards: {len(cat.cards)}  rejected: {len(cat._rejected)}  grades: {dict(sorted(grades.items()))}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="lepto", description="The Leptokurtic research catalog")
    ap.add_argument("--catalog", default="catalog")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("discover")
    d.add_argument("--source", choices=["arxiv", "openalex", "all"], default="all")
    d.add_argument("--limit", type=int)
    d.add_argument("--config", default="config/queries.yaml")
    d.set_defaults(fn=cmd_discover)

    i = sub.add_parser("ingest")
    i.add_argument("file")
    i.set_defaults(fn=cmd_ingest)

    r = sub.add_parser("reviews")
    r.add_argument("--no-details", action="store_true")
    r.add_argument("--max-details", type=int)
    r.set_defaults(fn=cmd_reviews)

    sub.add_parser("rescore").set_defaults(fn=cmd_rescore)

    b = sub.add_parser("build-site")
    b.add_argument("--out", default="site")
    b.add_argument("--base-url", default="https://theleptokurtic.com")
    b.add_argument("--no-search", action="store_true", help="skip building the Pagefind search index")
    b.add_argument("--notebooks-dir", default="notebooks", help="also write notebooks here (for Open in Colab)")
    b.add_argument("--repo", help="owner/name on GitHub for correction links (default: $GITHUB_REPOSITORY)")
    b.set_defaults(fn=cmd_build_site)

    g = sub.add_parser("codegen", help="paper -> code: generate a strategy from a card (needs an LLM key)")
    g.add_argument("card_id")
    g.add_argument("--out", default="strategies/generated")
    g.add_argument("--pdf", help="full text from a PDF you are licensed to read (gives exact rules)")
    g.set_defaults(fn=cmd_codegen)

    ft = sub.add_parser("add-fulltext", help="re-assess a card from a PDF you are licensed to read")
    ft.add_argument("card_id", help="card id, or a folder of PDFs named <card-id>.pdf")
    ft.add_argument("pdf", nargs="?")
    ft.set_defaults(fn=cmd_fulltext)

    fd = sub.add_parser("add-fulltext-dir", help="re-assess every paper whose PDF is in a folder (any file names)")
    fd.add_argument("folder", help="folder of PDFs you are licensed to read, e.g. downloads from your library")
    fd.add_argument("--dry-run", action="store_true", help="only show which paper each PDF matches")
    fd.set_defaults(fn=cmd_fulltext_dir)

    oa = sub.add_parser("fulltext-oa", help="read legal open-access full texts (arXiv, OpenAlex, Unpaywall)")
    oa.add_argument("--limit", type=int, default=25)
    oa.set_defaults(fn=cmd_oa)

    fc = sub.add_parser("find-code", help="search GitHub for repositories that cite each paper")
    fc.add_argument("--limit", type=int, default=30)
    fc.set_defaults(fn=cmd_code)

    cs = sub.add_parser("check-submission", help="check a 'Submit facts' issue body; prints a markdown report")
    cs.add_argument("--body-file", required=True)
    cs.set_defaults(fn=cmd_check_submission)

    ap_ = sub.add_parser("apply-submission", help="apply an approved 'Submit facts' issue to its card")
    ap_.add_argument("--body-file", required=True)
    ap_.add_argument("--issue", type=int, required=True)
    ap_.add_argument("--user", required=True)
    ap_.set_defaults(fn=cmd_apply_submission)

    dd = sub.add_parser("dedupe", help="merge cards that are the same paper (preprint + journal version)")
    dd.add_argument("--notebooks-dir", default="notebooks")
    dd.set_defaults(fn=cmd_dedupe)

    mt = sub.add_parser("metrics", help="write today's row of catalog/metrics/daily.csv (the activity log)")
    mt.add_argument("--backfill", action="store_true", help="also rebuild past days from the bot's commit messages")
    mt.add_argument("--note", help="free-text note for today's row")
    mt.set_defaults(fn=cmd_metrics)

    rt = sub.add_parser("retriage", help="re-apply the scope rules to every card; remove ones now out of scope")
    rt.set_defaults(fn=cmd_retriage)

    pk = sub.add_parser("picks", help="today's three papers and ready-to-post text (X, Bluesky)")
    pk.add_argument("--date", help="YYYY-MM-DD (default today)")
    pk.add_argument("--make", action="store_true", help="choose and store the picks if the day has none yet")
    pk.add_argument("--base-url", default="https://theleptokurtic.com")
    pk.set_defaults(fn=cmd_picks)
    rp = sub.add_parser("replicate", help="run the validation harness and store APPROVE/CONDITIONAL/REJECT verdicts")
    rp.add_argument("card_id", nargs="?", help="one card; default: every card with strategies/generated/<id>.py")
    rp.add_argument("--strategy", help="path to a strategy file (default strategies/generated/<card_id>.py)")
    rp.add_argument("--label", default="implementation of the paper's rules (generated, checked)")
    rp.add_argument("--ticker", default="SPY")
    rp.add_argument("--limit", type=int, default=20)
    rp.add_argument("--sims", type=int, default=1000)
    # SECURITY (audit F1, 2026-12-22): AI-written code must not be written or run in a job that holds secrets
    # and push rights. Off unless LEPTO_ALLOW_UNSANDBOXED_CODEGEN=1, which only a sandboxed job may set.
    _sandboxed = os.getenv("LEPTO_ALLOW_UNSANDBOXED_CODEGEN") == "1"
    _cg_default = int(os.getenv("LEPTO_CODEGEN_LIMIT", "3")) if _sandboxed else 0
    rp.add_argument("--generate", type=int, default=_cg_default,
                    help="first write code for this many new papers (off by default until the sandboxed job exists)")
    rp.add_argument("--provider", help="data source: yahoo (default), openbb, ... (or set LEPTO_DATA_PROVIDER)")
    rp.set_defaults(fn=cmd_replicate)

    lk = sub.add_parser("lock", help="the locked test job for AI-written code (see leptokurtic/lockbox.py)")
    lk.add_argument("step", choices=["write", "fetch", "run", "propose"])
    lk.add_argument("--code", default="job/code")
    lk.add_argument("--inputs", default="job/inputs")
    lk.add_argument("--results", default="job/results")
    lk.add_argument("--strategy", help="run: the strategy file")
    lk.add_argument("--card", help="write: one card id instead of the best new papers")
    lk.add_argument("--limit", type=int, default=2)
    lk.add_argument("--ticker", default="SPY")
    lk.add_argument("--provider")
    lk.add_argument("--sims", type=int, default=1000)
    lk.set_defaults(fn=cmd_lock)

    dc = sub.add_parser("data-check", help="test a data source on this machine (default: OpenBB)")
    dc.add_argument("--provider", default="openbb")
    dc.add_argument("--source", help="OpenBB source: yfinance, fmp, polygon, tiingo, ... (or LEPTO_OPENBB_PROVIDER)")
    dc.add_argument("--symbol", default="SPY")
    dc.add_argument("--days", type=int, default=30)
    dc.set_defaults(fn=cmd_data_check)

    k = sub.add_parser("check-strategy", help="static look-ahead and sandbox checks for a strategy file")
    k.add_argument("file")
    k.set_defaults(fn=cmd_check)

    sub.add_parser("stats").set_defaults(fn=cmd_stats)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
