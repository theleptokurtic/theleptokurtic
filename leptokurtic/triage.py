"""Triage: is this an empirical, tradable strategy paper on US equities, ETFs or futures?

Deterministic and explainable: every decision carries the reasons that produced it, so a
reader (or a contributor filing a correction) can see exactly why a paper is in or out.
"""

from __future__ import annotations

import re

from leptokurtic import taxonomy as tx
from leptokurtic.schema import AssetClass, Decision, RawPaper, Region, TriageResult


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


def triage(p: RawPaper) -> TriageResult:
    text = paper_text(p)
    reasons: list[str] = []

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

    if decision == Decision.ACCEPT:
        reasons.append(
            f"in scope: {', '.join(a.value for a in in_scope_assets)}; region {region.value}; "
            f"relevance {relevance:.2f}"
        )
    return TriageResult(decision=decision, relevance=round(relevance, 3), asset_classes=assets,
                        region=region, reasons=reasons)
