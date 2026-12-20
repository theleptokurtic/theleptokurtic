"""Triage: is this an empirical, tradable strategy paper on US equities, ETFs or futures?

Deterministic and explainable: every decision carries the reasons that produced it, so a
reader (or a contributor filing a correction) can see exactly why a paper is in or out.
"""

from __future__ import annotations

import re

from leptokurtic import taxonomy as tx
from leptokurtic.schema import AssetClass, Decision, RawPaper, Region, Source, TriageResult


def _hits(text: str, patterns: list[str]) -> list[str]:
    return [p for p in patterns if re.search(p, text, flags=re.I)]


def paper_text(p: RawPaper) -> str:
    return " ".join(filter(None, [p.title, p.abstract, p.comment or ""]))


def detect_asset_classes(text: str) -> list[AssetClass]:
    found = [AssetClass(k) for k, pats in tx.ASSET_CLASSES.items() if _hits(text, pats)]
    # "options" is easy to over-match in prose ("trading options" = choices). Only keep it
    # when a derivatives-specific term is present too.
    if AssetClass.OPTIONS in found and not re.search(
        r"implied volatility|option pric|strike|\bgreeks\b|straddle|super-?hedg|derivative", text, re.I
    ):
        found.remove(AssetClass.OPTIONS)
    return found


def detect_region(text: str) -> Region:
    us = bool(_hits(text, tx.US_MARKERS))
    non_us = bool(_hits(text, tx.NON_US_MARKERS))
    if us and non_us:
        return Region.US_AND_INTL
    if us:
        return Region.US
    if non_us:
        return Region.NON_US
    return Region.UNKNOWN


def is_foundation(p: RawPaper, text: str) -> str | None:
    """Classic theory kept regardless of region: pre-2000 work by a foundational author or on a foundational topic.
    (The year limit stops modern authors who merely share a famous surname from qualifying.)"""
    year = p.published.year if p.published else 9999
    if year >= 2000:
        return None
    if _hits(" ".join(p.authors or []), tx.FOUNDATION_AUTHORS):
        return "foundational author"
    if _hits(text, tx.FOUNDATION_TOPICS):
        return "foundational topic"
    return None


def finance_subject(p: RawPaper, abstract: str | None = None) -> bool:
    """True when the journal, title or stored abstract shows a finance subject (see taxonomy.FINANCE_*).
    arXiv papers come from q-fin listings and always pass."""
    if p.source == Source.ARXIV:
        return True
    if _hits(p.venue or "", tx.FINANCE_VENUE_TERMS) or _hits(p.title or "", tx.FINANCE_TITLE_TERMS):
        return True
    return bool(abstract) and len(_hits(abstract, tx.FINANCE_TITLE_TERMS)) >= 2


NOT_FINANCE = ("not a finance paper: no finance subject in its title, journal or abstract "
               "(it matched a search word used in another field)")


def title_scope(title: str, region: Region, decision: Decision, text: str | None = None) -> tuple[Decision, str] | None:
    """Scope rules keyed on the title, so they also work for cards whose abstract we may not store (text=None).

    * crypto is the subject of the title:
        - and nothing in title/abstract points to US stocks, ETFs or futures      -> reject
        - but the abstract also tests US stocks/ETFs (e.g. crypto -> S&P 500 risk) -> scope check
        - abstract not available to re-read                                       -> scope check
    * a single non-US market named in the title, no US marker in it -> at most 'scope check', even when the abstract
      mentions the US in passing (a real US comparison is kept, but a person confirms it first)
    """
    if _hits(title, tx.CRYPTO_MARKERS) and not _hits(title, tx.TITLE_IN_SCOPE):
        if text is not None and not (_hits(text, tx.TITLE_IN_SCOPE) and _hits(text, tx.US_MARKERS)):
            return Decision.REJECT, "crypto markets are the subject (current scope: US equities, ETFs, futures)"
        if decision != Decision.REJECT:
            return Decision.REVIEW, "crypto-led study; check how much of it tests US stocks, ETFs or futures"
    if (decision == Decision.ACCEPT and region == Region.US_AND_INTL
            and _hits(title, tx.NON_US_MARKERS) and not _hits(title, tx.US_MARKERS)):
        return Decision.REVIEW, ("mainly about a non-US market; the US comparison may be minor, so it waits for a "
                                 "scope check")
    return None


def triage(p: RawPaper) -> TriageResult:
    text = paper_text(p)
    reasons: list[str] = []
    found = is_foundation(p, text)
    if found:
        assets = detect_asset_classes(text)
        return TriageResult(decision=Decision.ACCEPT, relevance=1.0, asset_classes=assets, region=detect_region(text),
                            reasons=[f"foundations: {found}; classic market-independent theory, kept regardless "
                                     "of region or era"])
    if not finance_subject(p, p.abstract):
        return TriageResult(decision=Decision.REJECT, relevance=0.0, asset_classes=[], region=Region.UNKNOWN,
                            reasons=[NOT_FINANCE])

    # 1. Relevance: strategy language + empirical language.
    pos = _hits(text, tx.RELEVANCE_POSITIVE)
    emp = _hits(text, tx.RELEVANCE_EMPIRICAL)
    relevance = min(1.0, 0.12 * len(pos) + 0.15 * len(emp))
    if not pos:
        reasons.append("no trading-strategy language (strategy, backtest, portfolio, returns...)")
    if not emp:
        reasons.append("no sign of an empirical test on market data")

    # 2. Hard exclusions: not a strategy paper.
    blockers = {k: _hits(text, pats) for k, pats in tx.NON_STRATEGY.items()}
    blockers = {k: v for k, v in blockers.items() if v}

    # 3. Scope: asset class and region.
    assets = detect_asset_classes(text)
    region = detect_region(text)
    in_scope_assets = [a for a in assets if a.value in tx.IN_SCOPE_ASSETS]

    decision = Decision.ACCEPT
    if "survey_or_book" in blockers or "software_library" in blockers:
        decision = Decision.REJECT
        reasons.append(f"not a single strategy study ({', '.join(blockers)})")
    elif "simulation_only" in blockers and not emp:
        decision = Decision.REJECT
        reasons.append("simulation-only study, no test on real market data")
    elif "pricing_or_hedging" in blockers or (AssetClass.OPTIONS in assets and not in_scope_assets):
        decision = Decision.REJECT
        reasons.append("options/derivatives pricing: deferred to the options release")
    elif region == Region.NON_US:
        decision = Decision.REJECT
        reasons.append("tested only outside the US (current scope: US markets)")
    elif relevance < 0.3:
        decision = Decision.REJECT
        reasons.append(f"low strategy relevance ({relevance:.2f})")
    elif not in_scope_assets:
        decision = Decision.REJECT if assets else Decision.REVIEW
        reasons.append("asset class not in scope (US equities, ETFs, futures)" if assets
                       else "asset class not stated in the abstract")
    elif region == Region.UNKNOWN:
        decision = Decision.REVIEW
        reasons.append("market/region not stated in the abstract")
    elif "pure_theory" in blockers or "simulation_only" in blockers:
        decision = Decision.REVIEW
        reasons.append(f"mostly {' / '.join(blockers)}; empirical part may be small")

    by_title = title_scope(p.title, region, decision, text)
    if by_title and decision != Decision.REJECT:
        decision = by_title[0]
        reasons.append(by_title[1])

    if decision == Decision.ACCEPT:
        reasons.append(
            f"in scope: {', '.join(a.value for a in in_scope_assets)}; region {region.value}; "
            f"relevance {relevance:.2f}"
        )
        if region == Region.US_AND_INTL:
            reasons.append("compares or combines US and non-US markets: kept, because the US evidence is part of it")
    return TriageResult(decision=decision, relevance=round(relevance, 3), asset_classes=assets,
                        region=region, reasons=reasons)
