"""The end-to-end research chain every catalog entry moves through.

    Discovered -> Carded -> Scored -> Replicated -> Verdict -> Monitored

This is the project's reason to exist: other tools stop at one link (find, summarise,
replicate, or generate code). Each card shows how far along the chain it is, so a reader
always knows whether they are looking at a claim, an assessed claim, or a tested one.
"""

from __future__ import annotations

STAGES = ["discovered", "carded", "scored", "replicated", "verdict", "monitored"]
STAGE_LABELS = {
    "discovered": "Discovered",
    "carded": "Carded",
    "scored": "Scored",
    "replicated": "Replicated",
    "verdict": "Verdict",
    "monitored": "Monitored",
}
STAGE_HELP = {
    "discovered": "Found by automated search of arXiv / OpenAlex (journals, SSRN, NBER).",
    "carded": "Key facts extracted into a structured strategy card, each with its source quote.",
    "scored": "Deterministic credibility score computed from the card (rubric v1).",
    "replicated": "Re-tested independently: by our validation harness, or by an external reviewer.",
    "verdict": "APPROVE / CONDITIONAL / REJECT from walk-forward, Monte Carlo and PBO tests.",
    "monitored": "Re-run on new data each quarter to track post-publication decay.",
}


def stage_of(card_dict: dict) -> str:
    """Highest stage reached, from a card's public JSON."""
    rep = card_dict.get("replication") or {}
    if rep.get("monitoring"):
        return "monitored"
    if rep.get("verdict"):
        return "verdict"
    if rep.get("status") in {"replicated", "external"}:
        return "replicated"
    if card_dict.get("score"):
        return "scored"
    if card_dict.get("extraction"):
        return "carded"
    return "discovered"
