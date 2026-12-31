"""Static site generator for theleptokurtic.com.

Output is plain HTML/CSS/JS (no server, no build tools) so it deploys anywhere:
GitHub Pages, Cloudflare Pages, Netlify or any static host. Search and filters run in the
browser over catalog.json, which is also published as open data.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections import Counter
from datetime import date
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

from leptokurtic import __version__
from leptokurtic.catalog import Catalog
from leptokurtic.chain import STAGE_HELP, STAGE_LABELS, STAGES, stage_of
from leptokurtic.metrics import NI_COVERAGE, display_grade
from leptokurtic.notebooks import build_notebook, write_notebook
from leptokurtic.picks import recent_days
from leptokurtic.score import GRADES, RUBRIC_VERSION
from leptokurtic.site.digest import atom_feed, daily_feed, weeks
from leptokurtic.site.glossary import GLOSSARY, LEARNING_PATH
from leptokurtic.taxonomy import STRATEGY_TYPES, strategy_types

HERE = Path(__file__).parent
# each strategy family gets its own colour, used consistently on chips across the site
FAMILY_HUES = {
    "momentum": "violet", "trend_following": "indigo", "mean_reversion": "teal", "stat_arb_pairs": "cyan",
    "value_fundamental": "emerald", "carry_term_structure": "lime", "volatility": "rose",
    "seasonality_calendar": "amber", "event_driven": "orange", "sentiment_text": "pink",
    "technical_indicators": "sky", "factor_investing": "blue", "allocation_portfolio": "fuchsia",
    "regime_macro": "purple", "microstructure_execution": "slate",
}
FAMILY_LABELS = {
    "momentum": "Momentum", "trend_following": "Trend following", "mean_reversion": "Mean reversion",
    "stat_arb_pairs": "Stat arb / pairs", "value_fundamental": "Value / fundamental",
    "carry_term_structure": "Carry / term structure", "volatility": "Volatility",
    "seasonality_calendar": "Seasonality", "event_driven": "Event-driven", "sentiment_text": "Sentiment / text",
    "technical_indicators": "Technical indicators", "factor_investing": "Factor investing",
    "allocation_portfolio": "Allocation", "regime_macro": "Regime / macro",
    "microstructure_execution": "Microstructure",
}
METHOD_LABELS = {"deep_learning": "Deep learning", "reinforcement_learning": "Reinforcement learning",
                 "llm": "LLM", "classical_ml": "Classical ML", "econometric": "Econometric",
                 "stochastic_control": "Stochastic control"}
ASSET_LABELS = {"equities": "US equities", "etfs": "ETFs", "futures": "Futures", "options": "Options",
                "fx": "FX", "crypto": "Crypto", "fixed_income": "Fixed income"}


def grade_badge(s: dict, size: str = "") -> Markup:
    """The grade box shown everywhere a paper appears. Under half the checklist found -> a grey 'Not enough info'
    box instead of a letter: an E built from a short abstract says more about the abstract than the research."""
    total, cov, g = float(s.get("total", s.get("score", 0))), float(s["coverage"]), s["grade"]
    found = round(cov * 6)
    cls = "grade" + (f" grade-{size}" if size else "")
    if cov < NI_COVERAGE:
        label = (f"Not enough information to grade yet: the text we could read shows {found} of the 6 things we "
                 f"check (provisional score {total:.0f} out of 100)")
        return Markup(f'<div class="{cls} grade-ni" role="img" aria-label="{escape(label)}" title="{escape(label)}">'
                      f'<span class="g" aria-hidden="true">?</span>'
                      f'<span class="n" aria-hidden="true">{found}/6 facts</span></div>')
    label = f"Credibility grade {g}, {total:.0f} out of 100"
    return Markup(f'<div class="{cls} grade-{escape(g)}" role="img" aria-label="{escape(label)}">'
                  f'<span class="g" aria-hidden="true">{escape(g)}</span>'
                  f'<span class="n" aria-hidden="true">{total:.0f}{"/100" if size == "lg" else ""}</span></div>')


GRADE_WORDS = {
    "A": "strong evidence by our checklist",
    "B": "solid evidence with some gaps",
    "C": "mixed evidence",
    "D": "weak evidence",
    "E": "very weak or mostly unverifiable evidence",
}


def plain_english(d: dict) -> list[str]:
    """Three or four short sentences a beginner can act on, built only from the card's facts."""
    x, s, t = d["extraction"], d["score"], d["triage"]
    fams = [FAMILY_LABELS.get(f, f).lower() for f in x["families"][:2]]
    assets = [ASSET_LABELS.get(a, a) for a in t["asset_classes"] if a in ("equities", "etfs", "futures")]
    what = f"a {' / '.join(fams)} strategy" if fams else "a trading strategy"
    where = f" on {x['instruments'][0]}" if x["instruments"] else (f" on {' and '.join(assets)}" if assets else "")
    yrs = x["sample_years"]["value"]
    when = ""
    if x["sample_start"]["value"]:
        when = f", using data from {x['sample_start']['value']} to {x['sample_end']['value']}"
    elif yrs:
        when = f", using about {yrs:g} years of data"
    out = [x.get("summary") or f"This paper tests {what}{where}{when}."]
    checked = round(s["coverage"] * 6)
    if s["coverage"] < NI_COVERAGE:
        trust = (f"Not graded yet: the text we could read shows only {checked} of the 6 things we check, so a letter "
                 "grade would describe the abstract, not the research. Reading the full paper would settle it.")
    else:
        trust = f"Our grade is {s['grade']} ({s['total']:.0f}/100): {GRADE_WORDS[s['grade']]}."
    out.append(trust)
    gaps = []
    if x["t_stat"]["value"] is None and x["sharpe"]["value"] is None:
        gaps.append("no headline statistic (Sharpe ratio or t-stat)")
    if not (x["out_of_sample"]["value"] or x["walk_forward"]["value"]):
        gaps.append("no out-of-sample test mentioned")
    if not x["transaction_costs"]["value"]:
        gaps.append("trading costs not mentioned")
    if yrs is not None and yrs < 10:
        gaps.append(f"a short test period ({yrs:g} year{'' if yrs == 1 else 's'})")
    if any(pen["name"] == "Overfitting risk" for pen in s["penalties"]):
        gaps.append("a flexible model on limited data, which raises overfitting risk")
    if gaps:
        out.append("What to watch for: " + "; ".join(gaps[:3]) + ".")
    out.append("Treat it as an idea to test, not a result to trade. "
               "The notebook below gives you a runnable starting point.")
    return out


def _index_row(d: dict) -> dict:
    p, x, s = d["paper"], d["extraction"], d["score"]
    return {
        "id": d["id"], "title": p["title"], "authors": p["authors"][:6], "year": (p["published"] or "")[:4],
        "venue": p["venue"] or ("arXiv " + p["source_id"] if p["source"] == "arxiv" else p["source"]),
        "score": s["total"], "grade": s["grade"], "coverage": s["coverage"], "flags": s["flags"],
        "dg": display_grade(s["grade"], s["coverage"]),
        "families": x["families"], "methods": x["methods"],
        "assets": [a for a in d["triage"]["asset_classes"] if a in ("equities", "etfs", "futures")],
        "region": d["triage"]["region"], "stage": stage_of(d), "decision": d["triage"]["decision"],
        "summary": x.get("summary") or "", "url": p["url"],
        "hues": [FAMILY_HUES.get(f, "slate") for f in x["families"]],
        "verified": (d.get("verification") or {}).get("status"),
        "fulltext": bool(d.get("fulltext")),
    }


def screener_rows(cards: list[dict], reviews: list[dict]) -> list[dict]:
    """Compact rows for the screener (one table of papers and practitioner reviews). Short keys keep the file
    small; every value is a fact already shown on the paper's page, with its quote there."""
    def v(x, k):
        val = (x.get(k) or {}).get("value")
        return None if val in (None, "", False) else val

    rows = []
    for d in cards:
        p, x, s = d["paper"], d["extraction"], d["score"]
        rep = d.get("replication") or {}
        cands = (d.get("verification") or {}).get("code_candidates") or []
        rows.append({
            "k": "p", "id": d["id"], "t": p["title"], "y": (p["published"] or "")[:4],
            "fam": x["families"][:4], "ty": strategy_types(x["families"]),
            "a": [a for a in d["triage"]["asset_classes"] if a in ("equities", "etfs", "futures")],
            "r": d["triage"]["region"], "g": display_grade(s["grade"], s["coverage"]), "s": round(s["total"]),
            "sh": v(x, "sharpe"), "ts": v(x, "t_stat"), "yr": v(x, "sample_years"),
            "y0": v(x, "sample_start"), "y1": v(x, "sample_end"),
            "oos": bool(v(x, "out_of_sample")), "wf": bool(v(x, "walk_forward")), "tc": bool(v(x, "transaction_costs")),
            "mt": bool(v(x, "multiple_testing")), "ft": bool(d.get("fulltext")),
            "code": bool(v(x, "code_url")) or bool(cands),
            "v": rep.get("verdict"), "osr": rep.get("oos_sharpe") if rep.get("verdict") else None,
            "st": stage_of(d),
        })
    for r in reviews:
        if r.get("section") == "data":
            continue
        rows.append({
            "k": "r", "id": r["id"], "t": r["title"], "y": str(r.get("data_end") or ""),
            "fam": r.get("families", [])[:4], "ty": strategy_types(r.get("families", [])),
            "a": ["futures"] if "futures" in (r.get("portfolio") or "").lower() else ["equities"]
            if re.search(r"stock|equit|s&p|etf", r.get("portfolio") or "", re.I) else [],
            "r": "us", "g": f"R{r['rating']}" if r.get("rating") else "R?", "s": None,
            "sh": None, "ts": None, "yr": r.get("data_years"), "y0": r.get("data_start"), "y1": r.get("data_end"),
            "oos": bool(r.get("oos_reported")), "wf": False, "tc": bool(r.get("costs_tested")), "mt": False,
            "ft": True, "code": False, "v": None, "osr": None, "st": "replicated", "src": r.get("provider"),
        })
    return rows


def fulltext_priority(d: dict) -> float:
    """Rank abstract-only cards by how much a full text would help (higher first).

    Low coverage means many facts are unknown; citations measure interest; a reported Sharpe or
    t-statistic means a strong claim that deserves checking; the family is the reader's interest.
    """
    s, x, p = d["score"], d["extraction"], d["paper"]
    claim = 10 if (x["sharpe"]["value"] is not None or x["t_stat"]["value"] is not None) else 0
    return round((1 - s["coverage"]) * 50 + min(p.get("cited_by") or 0, 200) / 4 + claim
                 + (5 if x["families"] else 0), 1)


def fulltext_wanted(cards: list[dict]) -> list[dict]:
    out = []
    for d in cards:
        if d.get("fulltext") or (d.get("verification") or {}).get("status"):
            continue
        if d["triage"]["decision"] == "reject":
            continue
        out.append({**_index_row(d), "priority": fulltext_priority(d), "cited_by": d["paper"].get("cited_by"),
                    "doi": d["paper"].get("doi"), "oa_checked": (d.get("verification") or {}).get("oa_checked_none")})
    return sorted(out, key=lambda r: -r["priority"])


GLOSSARY_LETTERS = [chr(c) for c in range(65, 91)] + ["0-9", "#"]
FEATURED_TERMS = ["Sharpe ratio", "Maximum drawdown", "Drawdown", "Alpha", "Beta", "Backtest", "Look-ahead bias",
                  "Overfitting", "Momentum", "Mean reversion", "Volatility", "Walk-forward", "Transaction costs",
                  "Survivorship bias", "Out-of-sample", "Hedge fund"]


def letter_file(L: str) -> str:
    return {"0-9": "0-9.html", "#": "symbols.html"}.get(L, f"{L.lower()}.html")


# Existing glossary terms that also get "seen in N papers" links (curated: specific enough to match precisely).
LINKED_TERMS = {
    "Deflated Sharpe ratio": r"deflated sharpe", "Probability of backtest overfitting": r"backtest overfitting|\bpbo\b",
    "Hierarchical risk parity": r"hierarchical risk parity|\bhrp\b", "Factor zoo": r"factor zoo",
    "Betting against beta": r"betting against beta", "Time-series momentum": r"time[- ]series momentum",
    "Cointegration": r"cointegrat", "Hidden Markov model": r"hidden markov", "Kelly criterion": r"\bkelly\b",
    "Risk parity": r"risk[- ]parity", "Alpha decay": r"alpha decay", "Data snooping": r"data[- ]snooping",
    "Look-ahead bias": r"look[- ]ahead bias", "Survivorship bias": r"survivorship", "Market impact": r"market impact",
    "Implementation shortfall": r"implementation shortfall", "Black-Litterman": r"black[- ]litterman",
    "Contango": r"contango", "Backwardation": r"backwardation", "Roll yield": r"roll yield",
    "Alternative data": r"alternative data", "Factor crowding": r"crowd(ing|ed) (factor|trade)",
    "Reinforcement learning": r"reinforcement learning", "Sharpe ratio": r"sharpe ratio",
    "Information ratio": r"information ratio", "Change-point detection": r"change[- ]point",
}


def _gslug(s: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "term"


def _paper_text(d: dict) -> str:
    x = d["extraction"]
    snippets = " ".join(v.get("snippet") or "" for v in x.values() if isinstance(v, dict))
    return " ".join([d["paper"]["title"], d["paper"].get("abstract") or "", snippets])


def build_glossary(env, out: Path, catalog_dir: str, render, cards: list[dict] | None = None):
    """Render glossary/index.html and one page per letter from catalog/glossary/glossary.json, merged with the
    site's own emerging-terms file. Returns (pages, {card id: [(term, href), ...]}) for the paper pages."""
    src = Path(catalog_dir) / "glossary" / "glossary.json"
    if not src.exists():
        return [], {}
    data = json.loads(src.read_text(encoding="utf-8"))
    entries, meta = data["entries"], data["meta"]
    patterns: dict[str, str] = {}                                   # slug -> regex for paper mentions
    names = {e["term"].casefold(): e for e in entries}
    for term, pat in LINKED_TERMS.items():
        hit = names.get(term.casefold()) or next((e for n, e in names.items() if n.startswith(term.casefold())), None)
        if hit:
            patterns[hit["slug"]] = pat
    em_path = src.parent / "emerging.json"
    for t in (json.loads(em_path.read_text(encoding="utf-8")) if em_path.exists() else []):
        base = re.sub(r"\s*\(.*?\)\s*", " ", t["term"]).strip().casefold()
        dup = next((e for n, e in names.items()
                    if n == base or n.startswith(base + " (") or n.startswith(base + "s")), None)
        if dup:                                                       # already defined: just link papers to it
            patterns.setdefault(dup["slug"], t["pattern"])
            continue
        first = t["term"][0].upper()
        e = {"term": t["term"], "slug": _gslug(t["term"]), "letter": first if first.isalpha() else "0-9",
             "sort": t["term"].casefold(), "text": t["definition"], "see": [], "new": True, "em_cat": t["category"],
             "html": f"<p>{t['definition']}</p><p class=\"gl-src\">Definition by The Leptokurtic (CC BY 4.0).</p>"}
        entries.append(e)
        names[e["term"].casefold()] = e
        patterns[e["slug"]] = t["pattern"]
    entries.sort(key=lambda e: (e["letter"], e["sort"]))
    paper_terms: dict[str, list] = {}
    if cards:
        compiled = {slug: re.compile(pat, re.I) for slug, pat in patterns.items()}
        ranked = sorted(cards, key=lambda d: -d["score"]["total"])
        texts = [(d, _paper_text(d)) for d in ranked if d["triage"]["decision"] != "reject"]
        by_slug_tmp = {e["slug"]: e for e in entries}
        for slug, rx in compiled.items():
            hits = [d for d, t in texts if rx.search(t)]
            e = by_slug_tmp[slug]
            e["n_papers"] = len(hits)
            e["papers"] = [{"id": d["id"], "title": d["paper"]["title"],
                            "grade": display_grade(d["score"]["grade"], d["score"]["coverage"]).replace("NI", "?")}
                           for d in hits[:6]]
            for d in hits:
                paper_terms.setdefault(d["id"], []).append(
                    (e["term"], f"glossary/{letter_file(e['letter'])}#{slug}", e.get("new", False)))
    gdir = out / "glossary"
    gdir.mkdir()
    if (src.parent / "media").exists():
        shutil.copytree(src.parent / "media", gdir / "media")
    from leptokurtic.site.glossary_categories import CATEGORIES, classify, load_draft

    draft = load_draft(src.parent / "draft_categories.json")
    by_slug = {e["slug"]: e for e in entries}
    for e in entries:
        e["preview"] = (e["text"][:118] + "…") if len(e["text"]) > 120 else e["text"]
        e["cat"] = e.get("em_cat") or classify(e["term"], e["text"], draft)
    cat_counts = Counter(e["cat"] for e in entries)
    counts = Counter(e["letter"] for e in entries)
    g = {**meta, "count": len(entries), "references_html": data.get("references_html", "")}
    featured, seen = [], set()
    for name in FEATURED_TERMS:
        hit = next((e for e in entries if e["term"].casefold() == name.casefold()), None) or \
              next((e for e in entries if e["term"].casefold().startswith(name.casefold())), None)
        if hit and hit["slug"] not in seen and len(featured) < 9:
            featured.append(hit)
            seen.add(hit["slug"])
    examples = {L: [e["term"] for e in entries if e["letter"] == L][:3] for L in counts}
    common = dict(g=g, letters=GLOSSARY_LETTERS, counts=counts, by_slug=by_slug, total=len(entries),
                  categories=CATEGORIES, cat_counts=cat_counts,
                  n_images=sum("<img" in e["html"] for e in entries),
                  n_formulas=sum('class="math' in e["html"] for e in entries))
    new_terms = sorted([e for e in entries if e.get("new")], key=lambda e: -e.get("n_papers", 0))
    render("glossary_index.html", gdir / "index.html", page="glossary", root="../", featured=featured,
           examples=examples, new_terms=new_terms, **common)
    pages = ["glossary/index.html"]
    render("glossary_letter.html", gdir / "new-in-research.html", page="glossary", root="../",
           L="New in research", topic="new", entries=new_terms, has_math=False, **common)
    pages.append("glossary/new-in-research.html")
    for L in GLOSSARY_LETTERS:
        group = [e for e in entries if e["letter"] == L]
        if not group:
            continue
        render("glossary_letter.html", gdir / letter_file(L), page="glossary", root="../",
               L=L if L != "#" else "Symbols",
               entries=group, has_math=any('class="math' in e["html"] for e in group), **common)
        pages.append(f"glossary/{letter_file(L)}")
    for cat, label in CATEGORIES.items():
        group = sorted([e for e in entries if e["cat"] == cat], key=lambda e: e["sort"])
        render("glossary_letter.html", gdir / f"topic-{cat}.html", page="glossary", root="../", L=label,
               topic=cat, entries=group, has_math=any('class="math' in e["html"] for e in group), **common)
        pages.append(f"glossary/topic-{cat}.html")
    (gdir / "terms.json").write_text(json.dumps(
        [{"t": e["term"], "s": e["slug"], "f": letter_file(e["letter"]), "p": e["preview"], "c": e["cat"],
          **({"n": 1} if e.get("new") else {})} for e in entries],
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (gdir / "text.json").write_text(json.dumps({e["slug"]: e["text"].lower() for e in entries}, ensure_ascii=False,
                                               separators=(",", ":")), encoding="utf-8")
    for terms in paper_terms.values():
        terms.sort(key=lambda t: (not t[2], t[0]))
    return pages, paper_terms


def build_activity(render, out: Path, catalog_dir: Path, live_ids: set[str]) -> None:
    """Activity page + downloadable CSVs (catalog/metrics -> site/data)."""
    import csv

    from leptokurtic.metrics import EVENTS, read_daily

    mdir = catalog_dir / "metrics"
    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)
    event_files, recent = [], []
    if mdir.exists():
        for f in sorted(mdir.glob("*.csv")):
            shutil.copy2(f, data / f.name)
        for f in sorted(mdir.glob("events-*.csv"), reverse=True):
            with f.open(encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            event_files.append({"name": f.name, "month": f.stem.removeprefix("events-"), "rows": len(rows)})
            if len(recent) < 80:
                recent += [r for r in reversed(rows) if r["event"] != "rejected"][: 80 - len(recent)]
    daily = read_daily(catalog_dir)
    render("activity.html", out / "activity.html", page="activity", root="", daily=daily,
           latest=daily[-1] if daily else None, recent=recent, event_files=event_files, event_defs=EVENTS,
           live_ids=live_ids)


def _asset_version() -> str:
    """Short hash of the static files, appended as ?v= so browsers fetch changed CSS/JS at once."""
    import hashlib

    h = hashlib.sha256()
    # every stylesheet and script ("*.[cj]s" used to miss style.css, so CSS changes kept the old ?v= tag)
    for f in sorted([*(HERE / "static").glob("*.css"), *(HERE / "static").glob("*.js")]):
        h.update(f.read_bytes())
    return h.hexdigest()[:10]


def build(catalog_dir: str = "catalog", out_dir: str = "site", base_url: str = "https://theleptokurtic.com",
          repo: str | None = None, notebooks_dir: str | None = None) -> int:
    cat = Catalog(catalog_dir)
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    (out / "paper").mkdir(parents=True)
    (out / "review").mkdir()
    (out / "notebooks").mkdir()
    shutil.copytree(HERE / "static", out / "static")

    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape(["html"]))
    env.filters["family"] = lambda k: FAMILY_LABELS.get(k, k.replace("_", " ").title())
    env.filters["method"] = lambda k: METHOD_LABELS.get(k, k.replace("_", " ").title())
    env.filters["asset"] = lambda k: ASSET_LABELS.get(k, k)
    env.filters["famkey"] = lambda k: FAMILY_HUES.get(k, "slate")
    # audit F11: outside links come from paper metadata and code search; only http(s) may become a link
    env.filters["safe_url"] = lambda u: u if re.match(r"https?://", str(u or ""), re.I) else "#"
    env.filters["letterfile"] = letter_file
    env.globals["grade_badge"] = grade_badge

    cards = [c.public_dict() for c in cat.cards]
    for d in cards:
        d["stage"] = stage_of(d)
        d["plain"] = plain_english(d)
    rows = [_index_row(d) for d in cards]

    reviews_path = Path(catalog_dir) / "external" / "oxfordstrat.json"
    reviews = json.loads(reviews_path.read_text(encoding="utf-8")) if reviews_path.exists() else []
    review_ratings = Counter(r.get("rating") or "unrated" for r in reviews if r.get("section") != "data")

    stage_counts = Counter(r["stage"] for r in rows)
    reached = {s: sum(v for k, v in stage_counts.items() if STAGES.index(k) >= STAGES.index(s)) for s in STAGES}
    reached["discovered"] += len(cat._rejected)      # discovered includes papers triage turned away

    ctx = dict(
        site_name="The Leptokurtic", base_url=base_url.rstrip("/"), version=__version__,
        repo_url="https://github.com/" + (repo or os.getenv("LEPTO_REPO") or os.getenv("GITHUB_REPOSITORY")
                                          or "theleptokurtic/theleptokurtic"),
        built=date.today().isoformat(), rubric_version=RUBRIC_VERSION, grades=GRADES,
        asset_v=_asset_version(),
        stages=STAGES, stage_labels=STAGE_LABELS, stage_help=STAGE_HELP, reached=reached,
        n_papers=len(rows), n_review=sum(1 for r in rows if r.get("decision") == "review"),
        n_rejected=len(cat._rejected),
        n_reviews=sum(review_ratings.values()), review_ratings=review_ratings,
        grade_counts=Counter(r["dg"] for r in rows), n_ni=sum(1 for r in rows if r["dg"] == "NI"),
        family_labels=FAMILY_LABELS, method_labels=METHOD_LABELS, asset_labels=ASSET_LABELS,
        family_hues=FAMILY_HUES, glossary=GLOSSARY, learning_path=LEARNING_PATH,
        social=SOCIAL,
    )
    repo_url = ctx["repo_url"]

    def attach_notebook(entry: dict, kind: str) -> None:
        nb, code = build_notebook(entry, kind, site_url=ctx["base_url"])
        write_notebook(nb, out / "notebooks" / f"{entry['id']}.ipynb")
        if notebooks_dir:
            write_notebook(nb, Path(notebooks_dir) / f"{entry['id']}.ipynb")
        entry["nb"] = {"file": f"notebooks/{entry['id']}.ipynb", "code": code,
                       "template": nb["metadata"]["theleptokurtic"]["template"],
                       "colab": f"https://colab.research.google.com/github/{repo_url.split('github.com/')[1]}"
                                f"/blob/main/notebooks/{entry['id']}.ipynb"}

    def render(tpl: str, path: Path, **kw) -> None:
        path.write_text(env.get_template(tpl).render(**ctx, **kw), encoding="utf-8")

    for d in cards:
        attach_notebook(d, "paper")
    for r in reviews:
        if r.get("section") != "data":
            attach_notebook(r, "review")

    render("research.html", out / "research.html", page="research", root="")
    render("home.html", out / "index.html", page="home", root="", n_papers_home=len(cards))
    render("start.html", out / "start.html", page="start", root="")
    glossary_pages, paper_terms = build_glossary(env, out, catalog_dir, render, cards)
    render("reviews.html", out / "reviews.html", page="reviews", root="", reviews=reviews)
    render("methodology.html", out / "methodology.html", page="methodology", root="")
    render("about.html", out / "about.html", page="about", root="")
    res_path = Path(catalog_dir).resolve().parent / "config" / "resources.yaml"
    res = yaml.safe_load(res_path.read_text(encoding="utf-8")) if res_path.exists() else {"groups": []}
    render("resources.html", out / "resources.html", page="resources", root="", groups=res["groups"])
    wanted = fulltext_wanted(cards)
    render("fulltext_wanted.html", out / "fulltext-wanted.html", page="wanted", root="", wanted=wanted)
    from leptokurtic.byo_notebook import build_paper_to_python
    p2p = build_paper_to_python(repo_url.split("github.com/")[1], site_url=ctx["base_url"])
    write_notebook(p2p, out / "notebooks" / "paper_to_python.ipynb")
    if notebooks_dir:
        write_notebook(p2p, Path(notebooks_dir) / "paper_to_python.ipynb")
    render("paper_to_python.html", out / "paper-to-python.html", page="p2p", root="",
           p2p_colab=f"https://colab.research.google.com/github/{repo_url.split('github.com/')[1]}"
                     "/blob/main/notebooks/paper_to_python.ipynb")
    from leptokurtic.universal import build_universal
    uni = build_universal(repo_url.split("github.com/")[1], site_url=ctx["base_url"])
    write_notebook(uni, out / "notebooks" / "universal_backtest.ipynb")
    if notebooks_dir:
        write_notebook(uni, Path(notebooks_dir) / "universal_backtest.ipynb")
    render("backtest.html", out / "backtest.html", page="backtest", root="",
           uni_colab=f"https://colab.research.google.com/github/{repo_url.split('github.com/')[1]}"
                     "/blob/main/notebooks/universal_backtest.ipynb")
    for d in cards:
        render("paper.html", out / "paper" / f"{d['id']}.html", page="paper", root="../", c=d,
               key_terms=paper_terms.get(d["id"], [])[:12])
    from leptokurtic.external.oxfordstrat import short_citation
    review_pages = [r for r in reviews if r.get("section") != "data"]
    for r in review_pages:
        r["originator_short"] = short_citation(r.get("originator"))
    for r in review_pages:
        render("review.html", out / "review" / f"{r['id']}.html", page="review", root="../", r=r)

    (out / "catalog.json").write_text(json.dumps({"generated": ctx["built"], "rubric_version": RUBRIC_VERSION,
                                                  "papers": rows}, ensure_ascii=False), encoding="utf-8")
    (out / "catalog-full.json").write_text(
        json.dumps([{k: v for k, v in d.items() if k not in ("nb", "plain")} for d in cards], ensure_ascii=False),
        encoding="utf-8")
    (out / "reviews.json").write_text(
        json.dumps([{k: v for k, v in r.items() if k not in ("nb", "originator_short")} for r in reviews],
                   ensure_ascii=False), encoding="utf-8")
    if notebooks_dir:
        # drop committed notebooks of papers that were set aside or merged (paper and review notebooks stay)
        keep = {e["id"] for e in [*cards, *reviews] if "nb" in e}
        if keep:
            for f in Path(notebooks_dir).glob("*.ipynb"):
                if f.stem not in keep:
                    f.unlink()
    render("404.html", out / "404.html", page="404", root="/")
    # Weekly digest page + Atom feed (readers follow without giving us an email address)
    ws = weeks(cards, catalog_dir)
    render("whats_new.html", out / "whats-new.html", page="whatsnew", root="", weeks=ws)
    (out / "feed.xml").write_text(atom_feed(ws, ctx["base_url"], ctx["site_name"]), encoding="utf-8")
    # Today's 3 papers (picked by the nightly job, stored in catalog/daily_picks.json) + daily feed
    pick_days = recent_days(catalog_dir, cards)
    for day in pick_days:       # copies, so the paper pages keep their own wording
        day["papers"] = [{**d, "plain": [x.replace("The notebook below gives you", "The paper's page has")
                                         for x in d["plain"]]} for d in day["papers"]]
    render("today.html", out / "today.html", page="today", root="", days=pick_days)
    scr = screener_rows(cards, reviews)
    (out / "screener.json").write_text(json.dumps({"generated": ctx["built"], "rows": scr}, ensure_ascii=False,
                                                  separators=(",", ":")), encoding="utf-8")
    render("screener.html", out / "screener.html", page="screener", root="",
           n_rows=len(scr), n_papers_scr=sum(1 for r in scr if r["k"] == "p"),
           n_reviews_scr=sum(1 for r in scr if r["k"] == "r"),
           types=[{"key": k, **t, "families": [FAMILY_LABELS[f] for f in t["families"]],
                   "n": sum(1 for r in scr if k in r["ty"])} for k, t in STRATEGY_TYPES.items()])
    (out / "daily.xml").write_text(daily_feed(pick_days, ctx["base_url"], ctx["site_name"]), encoding="utf-8")
    costs_path = Path(catalog_dir).resolve().parent / "config" / "costs.yaml"
    costs = (yaml.safe_load(costs_path.read_text(encoding="utf-8")) if costs_path.exists() else None) or {}
    costs.setdefault("items", [])
    render("costs.html", out / "costs.html", page="costs", root="", costs=costs,
           costs_total=sum(float(i.get("monthly") or 0) for i in costs["items"]))
    build_activity(render, out, Path(catalog_dir), {d["id"] for d in cards})
    # Old addresses of merged duplicate papers -> the kept card (Cloudflare reads site/_redirects)
    merged_path = Path(catalog_dir) / "merged.json"
    merged = json.loads(merged_path.read_text(encoding="utf-8")) if merged_path.exists() else {}
    live = {d["id"] for d in cards}
    lines = []
    for old_id, new_id in sorted(merged.items()):
        if new_id in live and old_id not in live:
            lines += [f"/paper/{old_id}.html /paper/{new_id}.html 301", f"/paper/{old_id} /paper/{new_id} 301",
                      f"/notebooks/{old_id}.ipynb /notebooks/{new_id}.ipynb 301"]
    (out / "_redirects").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    (out / "CNAME").write_text("theleptokurtic.com\n", encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    # Cloudflare Pages headers: notebooks download as files; static assets cache well
    (out / "_headers").write_text(
        "/notebooks/*\n  Content-Type: application/x-ipynb+json\n  Content-Disposition: attachment\n"
        "/static/*\n  Cache-Control: public, max-age=86400\n"
        "/pagefind/*\n  Cache-Control: public, max-age=3600\n"
        "/catalog-full.json\n  Access-Control-Allow-Origin: *\n"   # open data: readable by local tools
        "/data/*\n  Content-Type: text/csv; charset=utf-8\n  Access-Control-Allow-Origin: *\n"
        "/catalog.json\n  Access-Control-Allow-Origin: *\n"
        "/screener.json\n  Access-Control-Allow-Origin: *\n"
        "/feed.xml\n  Content-Type: application/atom+xml; charset=utf-8\n  Access-Control-Allow-Origin: *\n"
        "/daily.xml\n  Content-Type: application/atom+xml; charset=utf-8\n  Access-Control-Allow-Origin: *\n"
        "/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n"
        f"  Strict-Transport-Security: max-age=31536000; includeSubDomains\n  Content-Security-Policy: {CSP}\n"
        "  X-Frame-Options: SAMEORIGIN\n  Cross-Origin-Opener-Policy: same-origin\n"
        "  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()\n",
        encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {ctx['base_url']}/sitemap.xml\n",
                                    encoding="utf-8")
    urls = (["", "research.html", "start.html", "reviews.html", "methodology.html", "about.html", "resources.html",
             "activity.html",
             "fulltext-wanted.html", "paper-to-python.html", "whats-new.html", "today.html", "costs.html",
             "screener.html", "backtest.html"]
            + [f"paper/{d['id']}.html" for d in cards] + glossary_pages
            + [f"review/{r['id']}.html" for r in review_pages])
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{ctx['base_url']}/{u}</loc></url>\n" for u in urls) + "</urlset>\n",
        encoding="utf-8")
    return 10 + len(cards) + len(review_pages) + len(glossary_pages)


# Official project accounts (shown in the Follow box and the footer)
SOCIAL = [
    {"name": "LinkedIn", "url": "https://www.linkedin.com/company/theleptokurtic"},
    {"name": "X", "url": "https://x.com/theleptokurtic"},
]

# Security headers (served by Cloudflare from site/_headers). The site loads nothing from other hosts;
# inline scripts/styles are needed by the page config, Pagefind UI and KaTeX; Pagefind search needs WebAssembly.
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; "
       "base-uri 'self'; form-action 'self'; frame-ancestors 'self'; upgrade-insecure-requests")


def run_pagefind(out_dir: str = "site") -> bool:
    """Build the static search index with Pagefind (needs Node; `npx` fetches it on first use)."""
    import shutil as _sh
    import subprocess

    npx = _sh.which("npx")
    if not npx:
        print("  npx not found: skipping search index (browse list still works)")
        return False
    r = subprocess.run([npx, "-y", "pagefind@1.6.0", "--site", out_dir], capture_output=True, text=True)
    print("  " + (r.stdout.strip().splitlines() or ["pagefind: no output"])[-1])
    return r.returncode == 0
