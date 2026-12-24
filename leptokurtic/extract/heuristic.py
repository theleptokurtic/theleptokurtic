"""Rule-based extraction of scoreable facts from a paper's text.

Design rule: every value we keep carries the exact snippet it was read from, so the
website can show "Sharpe 1.2 <- '...a Sharpe ratio of 1.2 after costs...'" and anyone can
check it. When a fact is not stated we leave it as None: unknown is never scored as good.
"""

from __future__ import annotations

import re
from datetime import date

from leptokurtic import taxonomy as tx
from leptokurtic.schema import Evidence, Extraction, RawPaper
from leptokurtic.triage import paper_text

_YEAR = r"(?:1[89]\d\d|20[0-4]\d)"
_SNIP = 70


def _span_snippet(text: str, start: int, end: int) -> str:
    a, b = max(0, start - _SNIP), min(len(text), end + _SNIP)
    return ("…" if a else "") + text[a:b].strip() + ("…" if b < len(text) else "")


def _snippet(text: str, m: re.Match) -> str:
    return _span_snippet(text, m.start(), m.end())


_MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
_NAME = r"[A-Z][^\s()\[\],;.]{1,30}"            # author surname, incl. accents PDFs split off ("Latan´e")
_NOT_MONTH = r"(?!(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\b)"
_CITE = re.compile(rf"(?:{_NOT_MONTH}{_NAME}|et al\.?)\s*[(\[]\s*{_YEAR}[a-z]?\s*[)\];,]"
                   rf"|\(\s*(?:{_NOT_MONTH}{_NAME}[^()]{{0,60}}?),?\s+{_YEAR}[a-z]?\s*[);]")


def _is_citation(text: str, s: int, e: int) -> bool:
    """Is the year at text[s:e] a reference to another paper ("Stambaugh (2003)", "Mendenhall [1992]",
    "(Fama and French, 2008)", "(Benjamini and Hochberg 1995;") rather than a date in this paper's data?"""
    before, after = text[max(0, s - 60):s], text[e:e + 3]
    m = re.search(rf"({_NAME}|et al\.?)\s*[(\[]\s*$", before)
    if m and not re.fullmatch(_MONTHS, m.group(1), re.I):
        return True
    if re.match(r"[a-z]?\s*[)\];]", after) and re.search(rf"\(\s*{_NAME}[^()]{{0,60}}$", before):
        tail = re.search(rf"({_NAME}|et al\.?),?\s*$", before)
        return bool(tail and not re.fullmatch(_MONTHS, tail.group(1), re.I))
    return False


def _about_cited_work(text: str, m: re.Match | int) -> bool:
    """True when the sentence holding the match (or position), up to that point, cites another paper, as in
    "McLean and Pontiff (2016) report that returns decline out of sample": that fact belongs to the cited work."""
    pos = m if isinstance(m, int) else m.start()
    start = max(text.rfind(". ", 0, pos), text.rfind("\n", 0, pos), pos - 300, 0)
    return bool(_CITE.search(text[start:pos]))


_NEG_BEFORE = re.compile(r"\b(not|no|never|without|neither|nor|ignor\w*|neglect\w*|omit\w*|lack\w*|absent|"
                         r"abstract\w* from|leave|left|beyond the scope|unable|may suffer from|"
                         r"prone to|vulnerable to|susceptible to|risk of)\b[^.;]{0,50}$", re.I)
_NEG_AFTER = re.compile(r"^[^.;]{0,80}\b(future (work|research)|left for|is not|are not|was not|were not|"
                        r"not (considered|included|addressed|accounted))\b", re.I)


def _negated(text: str, m: re.Match) -> bool:
    """Audit F5: "we do not account for transaction costs" or "out-of-sample testing is left to future work"
    mentions the practice without doing it, so it is not evidence that the paper did it."""
    start = max(text.rfind(". ", 0, m.start()), text.rfind("; ", 0, m.start()), m.start() - 120, 0)
    before = text[start:m.start()]
    if re.search(r"surviv\w*|pass\w*|withstand\w*|robust to", before, re.I):
        return False          # "no strategy survives a deflated Sharpe ratio": the test WAS run, nothing passed
    after = text[m.end():m.end() + 100]
    excluded = re.match(r"\W{0,3}(excluded|ignored|omitted)\b", after, re.I)
    if excluded or re.search(r"\b(excluding|gross of|before)\s+$", before, re.I):
        return True           # "returns (trading costs excluded)", "gross of transaction costs"
    return bool(_NEG_BEFORE.search(before) or _NEG_AFTER.search(after))


def _in_reference_title(text: str, m: re.Match) -> bool:
    """Inside a bibliography entry: "Thompson, R. 2004. The impact of fair disclosure: Trading costs and ..."."""
    return bool(re.search(r"(?:\b[A-Z]\.|[A-Z][a-z]+|[—–-]+)[,.]?\s+\(?(?:19|20)\d\d[a-z]?\)?\.\s+(?:[A-Z][^.]{0,120})?$",
                          text[max(0, m.start() - 170):m.start()]))


def _first(text: str, patterns: list[str]) -> Evidence:
    for p in patterns:
        for m in re.finditer(p, text, flags=re.I):
            credited = re.match(rf"[^.;]{{0,60}}\((?:see |e\.g\.,? )?{_NOT_MONTH}[A-Z][^()]{{0,60}}?\b(19|20)\d\d",
                                text[m.end():m.end() + 100])
            if not _about_cited_work(text, m) and not _negated(text, m) and not credited \
                    and not _in_reference_title(text, m):
                return Evidence(value=True, snippet=_snippet(text, m))
    return Evidence()


# Trading costs named as a property of stocks or markets, or as a caveat, not as something charged to the returns
_COSTS_NOT_CHARGED = re.compile(r"trade-?offs? between|expos\w+ (?:\w+ ){0,2}to|(?:stocks|firms|securities) with|"
                                r"\breduced (?:effective )?(?:bid-ask )?spreads", re.I)


def extract_costs(text: str) -> Evidence:
    """Trading costs the paper accounts for (Hand and Zhang 2017 only warns that costs could erase the returns)."""
    skip = []
    for p in tx.COST_PATTERNS:
        for m in re.finditer(p, text, flags=re.I):
            start = max(text.rfind(". ", 0, m.start()), m.start() - 120, 0)
            near = text[max(0, m.start() - 80):m.end() + 80]
            # "bid-ask spread" alone is often just a stock characteristic in a list of predictors
            bare_spread = p.startswith("bid") and not re.search(r"\bcosts?\b|\bnet of\b|\bpay|execut|slippage", near, re.I)
            if bare_spread or _COSTS_NOT_CHARGED.search(text[start:m.start()]):
                skip.append((m.start(), m.end()))
    for a, b in skip:
        text = text[:a] + "\x00" * (b - a) + text[b:]          # same length, so positions stay aligned
    return _first(text, tx.COST_PATTERNS)


def _tags(text: str, vocab: dict[str, list[str]]) -> list[str]:
    return [k for k, pats in vocab.items() if any(re.search(p, text, re.I) for p in pats)]


def extract_factor_model(text: str) -> Evidence:
    """Which factor model the paper's alpha is measured against, if any (most specific match wins)."""
    for label, pat in tx.FACTOR_MODELS:
        hits = list(re.finditer(pat, text, flags=re.I))
        if hits:
            # Quote the paper using the model, not a bare "(Hou, Xue, and Zhang 2016)" in its literature review
            named = next((m for m in hits if re.search(r"model|factors?|alpha|capm|carhart|ff5", m.group(0), re.I)), None)
            if named is None and all(_CITE.search(text[max(0, m.start() - 60):m.end() + 12]) for m in hits):
                continue
            return Evidence(value=label, snippet=_snippet(text, named or hits[0]))
    return Evidence()


def extract_sharpe(text: str) -> Evidence:
    pats = [
        # same line only ([ \t], not \s): "Sharpe ratio\n4 Empirical results" is a section number
        r"sharpe(?: ratio)?s?(?: of| is| was| equals| equal to| =| reaches| reaching| around| about| above| near)?"
        r"[ \t]*(?:approximately |about |roughly |~)?(-?\d+(?:\.\d+)?)",
        r"(-?\d+(?:\.\d+)?)[ \t]*(?:annuali[sz]ed )?sharpe",
    ]
    for p in pats:
        for m in re.finditer(p, text, flags=re.I):
            v = float(m.group(1))
            if not (-3 < v < 10) or _about_cited_work(text, m) or _not_own_value(text, m):
                continue                                  # years, percentages, others' results, labels
            return Evidence(value=v, snippet=_snippet(text, m))
    return Evidence()


def _not_own_value(text: str, m: re.Match) -> bool:
    """Audit F5: a number next to "Sharpe" that is not this strategy's ratio: a multiple ("2 times higher"),
    a table/figure/section label, a hurdle ("above 3.0"), or a benchmark's value."""
    before, after = text[max(0, m.start() - 60):m.start()], text[m.end():m.end() + 25]
    if re.match(r"\s*(x\b|×|times|-fold|fold)", after, re.I):
        return True
    if re.search(r"\b(table|figure|fig\.|panel|section|appendix|eq\.|equation)\s*$", before, re.I):
        return True
    if re.search(r"\b(table|figure|panel)\s+\d", text[max(0, m.start() - 15):m.end()], re.I):
        return True
    if re.search(r"\b(threshold|hurdle|cut-?off|requir\w*|must|should)\b[^.;]{0,30}$",
                 text[max(0, m.start() - 40):m.start(1)], re.I):        # "a hurdle of Sharpe above 3.0"
        return True
    # only a benchmark named right before "Sharpe" in the same clause: "the benchmark has a Sharpe ratio of 0.4"
    if re.search(r"\b(benchmark|buy[- ]and[- ]hold|passive|the market'?s?|the index'?s?)\b[^,;.]{0,25}$",
                 before, re.I):
        return True
    # or a sentence about rivals: "the closest competitors ... are TREND and WSTR, which achieve Sharpe ratios of 2.9"
    sent = text[max(text.rfind(". ", 0, m.start()), m.start() - 250, 0):m.start()]
    return bool(re.search(r"\b(competitors?|rivals?|baselines?|benchmark (strateg\w+|models?|portfolios?))\b",
                          sent, re.I))


def extract_t_stat(text: str) -> Evidence:
    crit = {1.645, 1.65, 1.96, 2.0, 2.33, 2.576, 2.58, 3.0}
    for m in re.finditer(r"t[- ]?stat(?:istic)?s?(?: of| =| above| exceeding)?[ \t]*(-?\d+(?:\.\d+)?)", text, re.I):
        if float(m.group(1)) in crit and re.search(r"(above|exceed\w*|greater than|beyond|larger than)[ \t]*$",
                                                   text[m.start():m.start(1)], re.I):
            continue          # "t-statistics above 1.96 are significant": the textbook cut-off, not a result
        # "falls from 1.9% (t = 4.4) before 2003 to 0.5% (t = 1.1) after 2003": the faded half is not the result
        if re.match(rf"\s*\)?\s*(?:before|until|prior to|pre-)\s*{_YEAR}\b[^.;]{{0,60}}\bto\b", text[m.end():m.end() + 100], re.I):
            continue
        hurdle = re.search(r"\b(threshold|hurdle|cut-?off|requir\w*|must|should)\b[^.;]{0,30}$",
                           text[max(0, m.start() - 40):m.start()], re.I)
        if abs(float(m.group(1))) < 50 and not hurdle and not _about_cited_work(text, m):
            return Evidence(value=float(m.group(1)), snippet=_snippet(text, m))
    return Evidence()


def extract_sample(text: str, published: date | None) -> tuple[Evidence, Evidence, Evidence]:
    """Find the test period. Returns (start, end, years).

    Strategy: scan year tokens left to right and take the first pair (y0 < y1) that sits
    within 45 characters and is joined by a range connector, so all of these parse:
    "from 2000 through 2021", "2015-2021", "August 2020 to December 2025",
    "03 January 2000 until 15 December 2014", "between 01/01/2015 and 28-08-2021",
    "(1980/01/01−2015/07/31)". Falls back to "N years / two decades / 65 months".
    """
    max_year = date.today().year            # data can run past v1 of a revised preprint
    years = [(m.start(), m.end(), int(m.group(0))) for m in re.finditer(rf"(?<!\d){_YEAR}(?!\d)", text)
             if not _is_citation(text, m.start(), m.end())]       # "Stambaugh (2003)" is not a sample date
    pairs = []
    for (s0, e0, y0), (s1, e1, y1) in zip(years, years[1:], strict=False):
        between = text[e0:s1]
        if s1 - e0 > 45 or not (y0 < y1 <= max_year) or y1 - y0 > 120:
            continue
        # allow date tails like "/01/01" or "-08" after the first year, month names / day numbers before the second
        tail = re.sub(r"^[/.-]\d{1,2}([/.-]\d{1,2})?", "", between)
        if re.search(r"\b(to|through|thru|until|till|and)\b|[-–−]", tail, re.I) and not re.search(r"[;:]|\bin\b", tail):
            pairs.append((s0, e1, y0, y1))
    # An abstract usually opens with its main sample and then names sub-periods, so there the first range stands.
    # A full paper has many incidental ranges (cited studies' periods, crisis episodes, robustness windows), so
    # there each range is ranked by its own sentence: own-sample wording raises it, a citation sinks it.
    pick = pairs[0] if pairs else None
    if len(text) >= 8000 and pairs:
        def rank(p):
            a = max(text.rfind(". ", 0, p[0]), p[0] - 300, 0)
            b = text.find(". ", p[1])
            b = min(b if b != -1 else len(text), p[1] + 300)
            sent = text[a:b]
            r = 0
            r += 3 * bool(re.search(r"\b(our|we|this paper'?s?)\b", sent, re.I)
                          or re.search(r"\bI (?:also )?[a-z]{3,}", sent))      # sole author: "I assemble ... 1900 to 2000"
            # "from 1991 to 1993 versus an estimate in this paper of 0.24%": the other study's period
            r -= 3 * bool(re.search(r"\b(versus|vs\.?|compared (?:with|to))\s+(?:an?|the|our|my)\s+estimate", sent, re.I))
            r += 3 * bool(re.search(r"sample period|(sample|data|dataset)\s+(covers?|spans?|runs?|consists|includes?|"
                                    r"is from|starts?|begins?|extends?)|(period|sample) (is|runs|extends) from", sent, re.I))
            r += 1 * bool(re.search(r"\b(sample|period|data|monthly|daily|quarterly|observations?)\b", sent, re.I))
            r += 2 * bool(re.search(r"\b(?:annual|monthly|weekly|daily) time series\b", sent, re.I))
            r -= 5 * bool(_CITE.search(sent))
            r += 2 * (p[0] < 3500)                         # the abstract states the main sample, not a sub-step's
            # "I use their 1980-1986 data": borrowed data that fills a gap
            r -= 5 * bool(re.search(r"\btheir\s+$", text[max(0, p[0] - 10):p[0]], re.I))
            # "the years studied (2000–2014)", "the full 15-year period": the paper naming its whole sample
            r += 4 * bool(re.search(r"\b(years|period|sample)\s+(studied|examined|analy[sz]ed|under study)|"
                                    r"\bfull[- ](sample|\d+-year)|\b(whole|entire) sample", sent, re.I))
            # "in 2012–2013 there was a period…", "during the 12-month 2011–2012 period": an episode, not the sample
            r -= 3 * bool(re.search(r"\b(in|during)\s+(the\s+)?(\d+-month\s+)?$", text[max(0, p[0] - 25):p[0]], re.I))
            return r
        best = max(pairs, key=lambda p: (rank(p), -p[0]))
        pick = best if rank(best) > 0 else None
    if pick:
        s0, e1, y0, y1 = pick
        # sub-periods listed together ("1975 to 1989 and 1990 to 2002") make up the full sample
        while True:
            nxt = re.match(rf"\s*(?:,|and|,\s*and)\s*({_YEAR})\s*(?:to|through|–|-)\s*({_YEAR})", text[e1:e1 + 40])
            if not (nxt and int(nxt.group(1)) in (y1, y1 + 1) and y1 < int(nxt.group(2)) <= max_year):
                break
            y1, e1 = int(nxt.group(2)), e1 + nxt.end()
        snip = _span_snippet(text, s0, e1)
        return (Evidence(value=y0, snippet=snip), Evidence(value=y1, snippet=snip),
                Evidence(value=float(y1 - y0), snippet=snip))
    m = re.search(rf"(?:since |from )?({_YEAR})\s*(?:\)\s*)?(?:onwards|onward|to date|to (?:the )?present|-present|–present)",
                  text, re.I)
    if m:
        y0, y1 = int(m.group(1)), (published.year if published else max_year)
        if y0 < y1:
            snip = _snippet(text, m)
            return (Evidence(value=y0, snippet=snip), Evidence(value=y1, snippet=snip + " [end = publication year]"),
                    Evidence(value=float(y1 - y0), snippet=snip))
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "twenty": 20}
    m = re.search(r"(\d{1,3}|one|two|three|four|five|ten|twenty)[- ](?:\+ )?(?:[a-z-]+ )?(years?|decades?|months?)\b",
                  text, re.I)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else words[m.group(1).lower()]
        unit = m.group(2).lower()
        yrs = n * 10 if unit.startswith("decade") else (n / 12 if unit.startswith("month") else n)
        if 0 < yrs <= 150:
            return Evidence(), Evidence(), Evidence(value=round(float(yrs), 2), snippet=_snippet(text, m))
    return Evidence(), Evidence(), Evidence()


def extract_code_url(p: RawPaper, text: str) -> Evidence:
    m = re.search(r"https?://(?:www\.)?(?:github\.com|gitlab\.com|bitbucket\.org)/[\w./-]+", text)
    if m:
        return Evidence(value=m.group(0).rstrip("."), snippet=_snippet(text, m))
    m = re.search(r"(code|replication files?|\bour (?:\w+ )?programs?)\s+(is|are)\s+(publicly |freely )?available", text, re.I)
    if m:
        return Evidence(value=True, snippet=_snippet(text, m))
    return Evidence()


def extract_instruments(text: str) -> list[str]:
    found = []
    for label, pat in [
        ("S&P 500", r"s&p ?500"), ("Dow Jones", r"dow jones"), ("Nasdaq", r"nasdaq"),
        ("E-mini S&P 500 futures", r"e-?mini"), ("VIX futures", r"vix futures"),
        ("Commodity futures", r"commodit(y|ies) futures"), ("Sector ETFs", r"sector (etfs?|funds?)"),
        ("GICS sectors", r"gics sectors"),
        ("CRSP stocks", r"\bcrsp\b"), ("Russell", r"russell \d{4}"),
    ]:
        if re.search(pat, text, re.I):
            found.append(label)
    m = re.search(r"(\d{1,4})\s+(?:most liquid )?(?:u\.?s\.? )?(stocks|futures (?:contracts|markets)|etfs)", text, re.I)
    if m:
        found.append(m.group(0))
    return found


def extract(p: RawPaper) -> Extraction:
    text = paper_text(p)
    start, end, years = extract_sample(text, p.published)
    sim = _first(text, tx.NON_STRATEGY["simulation_only"])
    return Extraction(
        families=_tags(text, tx.FAMILIES),
        methods=_tags(text, tx.METHODS),
        instruments=extract_instruments(text),
        sharpe=extract_sharpe(text),
        t_stat=extract_t_stat(text),
        sample_start=start,
        sample_end=end,
        sample_years=years,
        out_of_sample=_first(text, tx.OOS_PATTERNS),
        walk_forward=_first(text, tx.WALK_FORWARD_PATTERNS),
        multiple_testing=_first(text, tx.MULTIPLE_TESTING_PATTERNS),
        transaction_costs=extract_costs(text),
        capacity=_first(text, tx.CAPACITY_PATTERNS),
        code_url=extract_code_url(p, text),
        data_public=_first(text, tx.DATA_PUBLIC_PATTERNS),
        simulation_only=sim,
        factor_model=extract_factor_model(text),
        text_basis="abstract",
    )
