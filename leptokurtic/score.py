"""Deterministic credibility score (0-100) for a strategy paper.

The score answers one question: "How much should a practitioner trust that this result is
real and tradable?" It is NOT a forecast of returns. Each component cites the research
that motivates it; see METHODOLOGY.md for the full rubric and its limits.

  Evidence strength  25  t-stat vs. the t > 3.0 hurdle (Harvey, Liu & Zhu 2016)
  Sample length      20  longer samples -> smaller standard error of Sharpe (Lo 2002)
  Validation         20  walk-forward / hold-out; multiple-testing control
                         (Bailey & Lopez de Prado 2014; White 2000)
  Implementability   15  transaction costs and capacity modelled (Novy-Marx & Velikov 2016)
  Transparency       10  code and data available for independent replication
  Peer review        10  journal and venue quality (ABDC list via OpenAlex)
  Penalties              flexible models on short samples; simulation-only evidence

Unknown facts earn zero points, never partial credit, and `coverage` reports how much of
the rubric could actually be checked from the text that was read.
"""

from __future__ import annotations

import math

from leptokurtic.schema import Extraction, RawPaper, Score, ScoreComponent, TriageResult
from leptokurtic.taxonomy import FLEXIBLE_METHODS

RUBRIC_VERSION = "1.0"
GRADES = [(70, "A"), (55, "B"), (40, "C"), (25, "D"), (0, "E")]


def grade_for(total: float) -> str:
    return next(g for cut, g in GRADES if total >= cut)


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def evidence_strength(x: Extraction) -> ScoreComponent:
    t = _num(x.t_stat.value)
    sr = _num(x.sharpe.value)
    yrs = _num(x.sample_years.value)
    implied = None
    if t is None and sr is not None and yrs:
        implied = sr * math.sqrt(yrs)      # t ~ SR_annual * sqrt(years) for iid returns
    tt = t if t is not None else implied
    label = "t-stat" if t is not None else "implied t (Sharpe x sqrt(years))"
    if tt is None:
        if sr is not None:
            return ScoreComponent(name="Evidence strength", points=6, max_points=25,
                                  reason=f"Sharpe {sr:g} reported, but no sample length or t-stat "
                                         "to judge significance")
        return ScoreComponent(name="Evidence strength", points=0, max_points=25,
                              reason="no t-stat or Sharpe ratio reported in the text read")
    if tt >= 3.0:
        pts, why = 25, "clears the t > 3.0 multiple-testing hurdle"
    elif tt >= 2.0:
        pts, why = 12, "significant at 5% but below the t > 3.0 hurdle"
    else:
        pts, why = 0, "not statistically significant"
    return ScoreComponent(name="Evidence strength", points=pts, max_points=25,
                          reason=f"{label} = {tt:.2f}: {why}")


def sample_length(x: Extraction) -> ScoreComponent:
    yrs = _num(x.sample_years.value)
    if yrs is None:
        return ScoreComponent(name="Sample length", points=0, max_points=20, reason="test period not stated")
    for cut, pts in [(20, 20), (10, 14), (5, 8), (0, 3)]:
        if yrs >= cut:
            return ScoreComponent(name="Sample length", points=pts, max_points=20,
                                  reason=f"{yrs:g} years of data"
                                         + (" (short: few regimes covered)" if yrs < 10 else ""))
    raise AssertionError


def validation(x: Extraction) -> ScoreComponent:
    pts, parts = 0, []
    if x.walk_forward.value:
        pts += 12
        parts.append("walk-forward / non-anticipative testing")
    elif x.out_of_sample.value:
        pts += 8
        parts.append("out-of-sample test")
    else:
        parts.append("no out-of-sample test mentioned")
    if x.multiple_testing.value:
        pts += 8
        parts.append("controls for multiple testing")
    else:
        parts.append("no multiple-testing control")
    return ScoreComponent(name="Validation", points=pts, max_points=20, reason="; ".join(parts))


def implementability(x: Extraction) -> ScoreComponent:
    pts, parts = 0, []
    if x.transaction_costs.value:
        pts += 10
        parts.append("transaction costs considered")
    else:
        parts.append("no transaction costs mentioned")
    if x.capacity.value:
        pts += 5
        parts.append("liquidity/capacity discussed")
    return ScoreComponent(name="Implementability", points=pts, max_points=15, reason="; ".join(parts))


def transparency(x: Extraction) -> ScoreComponent:
    pts, parts = 0, []
    if x.code_url.value:
        pts += 6
        parts.append("code available")
    if x.data_public.value:
        pts += 4
        parts.append("public data")
    return ScoreComponent(name="Transparency", points=pts, max_points=10,
                          reason="; ".join(parts) or "no code or public-data statement")


def peer_review(p: RawPaper) -> ScoreComponent:
    lists = {s.lower() for s in p.venue_lists}
    if lists & {"abdc-a*", "abdc-a_star", "abdc-astar"}:
        return ScoreComponent(name="Peer review", points=10, max_points=10, reason=f"{p.venue} (ABDC A*)")
    if "abdc-a" in lists:
        return ScoreComponent(name="Peer review", points=9, max_points=10, reason=f"{p.venue} (ABDC A)")
    if p.venue and p.venue_type == "journal":
        return ScoreComponent(name="Peer review", points=6, max_points=10, reason=f"journal: {p.venue}")
    if p.journal_ref or (p.doi and p.source.value == "arxiv"):
        return ScoreComponent(name="Peer review", points=5, max_points=10,
                              reason=f"preprint with later publication ({p.journal_ref or p.doi})")
    return ScoreComponent(name="Peer review", points=2, max_points=10, reason="preprint, not peer reviewed")


def penalties(x: Extraction, t: TriageResult) -> list[ScoreComponent]:
    out: list[ScoreComponent] = []
    yrs = _num(x.sample_years.value)
    flexible = sorted(set(x.methods) & FLEXIBLE_METHODS)
    if flexible and (yrs is None or yrs < 10):
        out.append(ScoreComponent(name="Overfitting risk", points=-10, max_points=0,
                                  reason=f"flexible model ({', '.join(flexible)}) on a short or unstated sample"))
    if x.simulation_only.value:
        out.append(ScoreComponent(name="Simulation only", points=-15, max_points=0,
                                  reason="evidence comes from simulated markets, not real data"))
    return out


def coverage(x: Extraction, p: RawPaper) -> float:
    checks = [
        x.t_stat.value is not None or x.sharpe.value is not None,
        x.sample_years.value is not None,
        bool(x.out_of_sample.value or x.walk_forward.value),
        bool(x.transaction_costs.value),
        bool(x.code_url.value or x.data_public.value),
        bool(p.venue or p.journal_ref),
    ]
    return round(sum(checks) / len(checks), 3)


def score(p: RawPaper, x: Extraction, t: TriageResult) -> Score:
    comps = [evidence_strength(x), sample_length(x), validation(x), implementability(x),
             transparency(x), peer_review(p)]
    pens = penalties(x, t)
    total = max(0.0, min(100.0, sum(c.points for c in comps) + sum(c.points for c in pens)))
    cov = coverage(x, p)
    flags = []
    if x.text_basis == "abstract":
        flags.append("abstract_only")
    if cov < 0.5:
        flags.append("low_coverage")
    if t.decision.value == "review":
        flags.append("scope_review")
    return Score(total=round(total, 1), grade=grade_for(total), coverage=cov, components=comps,
                 penalties=pens, flags=flags, rubric_version=RUBRIC_VERSION)
