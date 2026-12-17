"""Practitioner reviews from Oxford Capital Strategies (oxfordstrat.com/resources/).

Each review is an independent backtest of a public-domain technical strategy, usually on
a 42-market US futures portfolio (1980 onwards) in MATLAB, with a sensitivity grid,
a with/without-costs comparison and an A/B/C/D rating.

How we use it (and why this is allowed):
  * Their terms permit copying and distributing site content for informational purposes
    provided the notice "Copyright (c) Oxford Capital Strategies Ltd. All rights reserved."
    is included. We store FACTS only (title, rating, test design, data period, cost
    assumption) plus a summary written in our own words, link back to the original page,
    and show their notice on every entry. Charts and prose are never copied.
  * In the end-to-end chain these count as an EXTERNAL REPLICATION: someone other than the
    original author re-tested the idea, with costs, over decades. That is evidence a paper
    abstract alone cannot give.
"""

from __future__ import annotations

import html as htmllib
import re
from datetime import date
from html.parser import HTMLParser

from pydantic import BaseModel, Field

from leptokurtic import taxonomy as tx
from leptokurtic.discover.base import HttpClient

RESOURCES_URL = "https://oxfordstrat.com/resources/"
COPYRIGHT = "Copyright © Oxford Capital Strategies Ltd. All rights reserved."
RATING_ORDER = {"A": 4, "B": 3, "C": 2, "D": 1}


class ExternalReview(BaseModel):
    id: str
    provider: str = "Oxford Capital Strategies"
    provider_url: str = "https://oxfordstrat.com/"
    copyright: str = COPYRIGHT
    title: str                       # e.g. "Gap Pattern – Type A"
    test: str | None = None          # e.g. "Filter & Exit"
    section: str = "strategy"        # strategy | indicator | data
    url: str
    rating: str | None = None        # A/B/C/D as published by the provider
    families: list[str] = Field(default_factory=list)
    # detail facts (filled when the review page is fetched)
    originator: str | None = None    # developer or book cited as the source of the rules
    concept: str | None = None
    portfolio: str | None = None
    data_start: int | None = None
    data_end: int | None = None
    data_years: float | None = None
    costs_tested: str | None = None  # e.g. "$50 round turn"
    sensitivity_points: int | None = None   # size of the parameter grid shown
    platform: str | None = None
    oos_reported: bool | None = None  # does the page describe an out-of-sample / hold-out test?
    summary: str | None = None       # OUR words, generated from the facts above
    detail_fetched: bool = False
    last_checked: date | None = None


# ----------------------------------------------------------------------------- listing

class _RowParser(HTMLParser):
    """Collect (section, href, link_text, rating) from the resources tables."""

    def __init__(self):
        super().__init__()
        self.rows: list[tuple[str, str, str, str | None]] = []
        self.section = ""
        self._in_tr = self._in_a = self._in_strong = False
        self._href = self._text = ""
        self._strongs: list[str] = []
        self._row_text = ""

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._in_tr, self._href, self._text, self._strongs, self._row_text = True, "", "", [], ""
        elif tag == "a" and self._in_tr:
            self._in_a, self._href = True, dict(attrs).get("href", "")
        elif tag == "strong" and self._in_tr:
            self._in_strong = True
            self._strongs.append("")

    def handle_endtag(self, tag):
        if tag == "a":
            self._in_a = False
        elif tag == "strong":
            self._in_strong = False
        elif tag == "tr" and self._in_tr:
            self._in_tr = False
            head = self._row_text.strip().upper()
            if not self._href and head.startswith(("REVIEWS OF", "DATA ANALYSIS")):
                self.section = ("indicator" if "INDICATOR" in head else
                                "data" if "DATA" in head else "strategy")
            elif self._href:
                rating = None
                if re.search(r"(rating|ranking)", self._row_text, re.I):
                    letters = [s.strip() for s in self._strongs if s.strip() in RATING_ORDER]
                    rating = letters[-1] if letters else None
                self.rows.append((self.section or "strategy", self._href, self._text.strip(), rating))

    def handle_data(self, data):
        if self._in_tr:
            self._row_text += data
            if self._in_a:
                self._text += data
            if self._in_strong and self._strongs:
                self._strongs[-1] += data


def split_title(link_text: str) -> tuple[str, str | None]:
    """'Gap Pattern – Type A (Test: Filter & Exit)' -> ('Gap Pattern – Type A', 'Filter & Exit')."""
    t = " ".join(htmllib.unescape(link_text).split())
    m = re.match(r"^(.*?)\s*\((?:Test:\s*)?([^()]*)\)\s*$", t)
    return (m.group(1).strip(), m.group(2).strip()) if m else (t, None)


def review_id(url: str) -> str:
    return "oxfordstrat-" + url.rstrip("/").rsplit("/", 1)[-1]


def classify(title: str) -> list[str]:
    fams = [k for k, pats in tx.FAMILIES.items() if any(re.search(p, title, re.I) for p in pats)]
    extra = {
        "trend_following": r"donchian|channel|moving average|dow theory|livermore|adx|directional|aroon|"
                           r"vortex|linear regression|breakout|keltner|momentum|swing",
        "mean_reversion": r"reversal|counter-trend|countertrend|oops|turtle soup|false breakout|%b|"
                          r"wyckoff|mean reversion",
        "technical_indicators": r"candlestick|doji|engulfing|hikkake|hook|heikin|narrow range|nr7|"
                                r"smash day|gap pattern|td sequential|td setup|bar|pattern|volume|"
                                r"bollinger|macd|rsi|squeeze",
        "seasonality_calendar": r"friday|one night stand",
        "regime_macro": r"intermarket|pathfinder|multiple time frames",
    }
    for fam, pat in extra.items():
        if re.search(pat, title, re.I) and fam not in fams:
            fams.append(fam)
    return fams


def parse_resources(html_text: str) -> list[ExternalReview]:
    p = _RowParser()
    p.feed(html_text)
    seen: set[str] = set()
    out: list[ExternalReview] = []
    for section, href, text, rating in p.rows:
        if "oxfordstrat.com" not in href:
            continue
        title, test = split_title(text)
        rid = review_id(href)
        if (rid, test) in seen:      # the site links one page from two titles in a few places
            rid = f"{rid}-{len(seen)}"
        seen.add((rid, test))
        out.append(ExternalReview(id=rid, title=title, test=test, section=section, url=href,
                                  rating=rating, families=classify(title)))
    return out


# ----------------------------------------------------------------------------- detail page

def _strip_tags(h: str) -> str:
    h = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", h, flags=re.I)
    h = re.sub(r"<sup>\s*th\s*</sup>", "th", h, flags=re.I)
    return " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", h)).split())


def _field(text: str, label: str, stop_labels: list[str]) -> str | None:
    stops = "|".join(re.escape(s) + r":" for s in stop_labels)
    m = re.search(rf"{re.escape(label)}:\s*(.+?)\s*(?={stops}|$)", text)
    if not m:
        return None
    val = re.split(r"\s+(?:I{1,3}|IV|V|VI)\.\s", m.group(1))[0]   # stop at the next section heading
    return val.strip(" .")


LABELS = ["Developer", "Concept", "Source", "Research Goal", "Specification", "Results", "Trade Setup",
          "Trade Entry", "Trade Exit", "Portfolio", "Data", "Testing Platform", "II. Sensitivity"]


def parse_detail(html_text: str, r: ExternalReview) -> ExternalReview:
    text = _strip_tags(html_text)
    out = r.model_copy(deep=True)
    others = lambda lab: [x for x in LABELS if x != lab]  # noqa: E731
    out.originator = _field(text, "Developer", others("Developer")) or _field(text, "Source", others("Source"))
    out.concept = _field(text, "Concept", others("Concept"))
    out.portfolio = _field(text, "Portfolio", others("Portfolio"))
    plat = _field(text, "Testing Platform", others("Testing Platform"))
    out.platform = plat.split(". ")[0].rstrip(".") if plat else None
    m = re.search(r"(\d+)\s+years?\s*\((\d{4})/\d\d/\d\d\s*[-–−]\s*(\d{4})/\d\d/\d\d\)", text)
    if m:
        out.data_years, out.data_start, out.data_end = float(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.search(r"Data:\s*(\d+)\s+years since (\d{4})", text)
        if m:
            out.data_years, out.data_start = float(m.group(1)), int(m.group(2))
    costs = re.findall(r"Commission\s*&\s*Slippage:\s*(\$\s?\d+[^)]*)\)", text)
    nonzero = [c.strip() for c in costs if not re.match(r"\$\s?0\b", c)]
    out.costs_tested = nonzero[0].lower() if nonzero else None
    grid = re.search(r"Sensitivity Test:\s*(.+?)(?:Position Sizing|$)", text)
    if grid:
        sizes = []
        for lo, hi, step in re.findall(r"\[\s*([\d.]+)\s*,\s*([\d.]+)\s*\]\s*,\s*Step\s*=\s*([\d.]+)", grid.group(1)):
            sizes.append(int(round((float(hi) - float(lo)) / float(step))) + 1)
        if sizes:
            n = 1
            for s in sizes:
                n *= s
            out.sensitivity_points = n
    scale = r"\s*/\s*".join(rf"(?:{g}|<strong>\s*{g}\s*</strong>)" for g in "ABCD")
    scales = list(re.finditer(scale, html_text))
    if scales:
        strong = re.search(r"<strong>\s*([ABCD])\s*</strong>", scales[-1].group(0))
        if strong:
            out.rating = strong.group(1)
    out.oos_reported = bool(re.search(r"out[- ]of[- ]sample|hold[- ]?out|walk[- ]forward", text, re.I))
    out.summary = summarize(out)
    out.detail_fetched = True
    out.last_checked = date.today()
    return out


def short_citation(src: str | None) -> str | None:
    """'Dahlquist, J. R., Bauer, R. J. (2012). Technical Analysis of Gaps. New Jersey: ...'
    -> 'Dahlquist & Bauer (2012), Technical Analysis of Gaps'. Plain names pass through."""
    if not src:
        return src
    m = re.match(r"^(?P<auth>.+?)\s*\((?P<y>\d{4})\)\.?\s*(?P<title>[^.]+)", src)
    if not m:
        return src
    names = [t.strip() for t in m.group("auth").split(",")]
    surnames = [n for n in names if len(n) > 2 and not re.fullmatch(r"([A-Z]\.\s?)+", n)]
    who = " & ".join(surnames[:2]) + (" et al." if len(surnames) > 2 else "")
    return f"{who} ({m.group('y')}), {m.group('title').strip()}"


def summarize(r: ExternalReview) -> str:
    """Our own summary, built only from extracted facts (no copied prose)."""
    bits = [f"Independent backtest of the {r.title}"]
    if r.originator:
        bits[0] += f" (rules from {short_citation(r.originator)})"
    if r.test:
        bits[0] += f", testing its {r.test.lower()}"
    where = []
    if r.portfolio:
        n = re.search(r"(\d+)\s+futures markets", r.portfolio)
        where.append(f"{n.group(1)} US futures markets" if n else r.portfolio)
    if r.data_start:
        where.append(f"{r.data_start}–{r.data_end}" if r.data_end else f"since {r.data_start}")
    if where:
        bits.append("on " + ", ".join(where))
    s = " ".join(bits) + "."
    if r.sensitivity_points:
        s += f" Results are shown across a {r.sensitivity_points:,}-point parameter grid"
        s += f", with and without {r.costs_tested} costs." if r.costs_tested else "."
    if r.rating:
        verdict = {"A": "strong", "B": "promising but not standalone", "C": "weak", "D": "no usable edge"}[r.rating]
        s += f" Provider rating {r.rating} ({verdict})."
    if r.oos_reported is False:
        s += " No separate out-of-sample hold-out is reported."
    return s


# ----------------------------------------------------------------------------- fetch + rank

def fetch_all(client: HttpClient | None = None, details: bool = True,
              max_details: int | None = None) -> list[ExternalReview]:
    client = client or HttpClient(min_interval=2.0)
    reviews = parse_resources(client.get(RESOURCES_URL).decode("utf-8", "replace"))
    if details:
        for i, r in enumerate(reviews):
            if r.section == "data" or (max_details is not None and i >= max_details):
                continue
            try:
                reviews[i] = parse_detail(client.get(r.url).decode("utf-8", "replace"), r)
            except Exception:   # a single bad page should not stop the run
                continue
    return reviews


def rank(reviews: list[ExternalReview]) -> list[ExternalReview]:
    """Provider rating first, then evidence depth (longer data, costs tested, bigger grid)."""
    def key(r: ExternalReview):
        return (
            RATING_ORDER.get(r.rating or "", 0),
            1 if r.costs_tested else 0,
            r.data_years or 0,
            r.sensitivity_points or 0,
        )
    return sorted(reviews, key=key, reverse=True)
