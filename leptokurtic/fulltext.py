"""Full-text assessment from a PDF you are licensed to read (e.g. via a university or public library).

What it does
  * Extracts the text of the PDF locally, drops the reference list, and re-runs extraction
    (heuristics, plus verified LLM refinement if configured) on the whole paper.
  * Replaces the card's extraction with text_basis="full_text" and rescores it, so the grade
    is no longer "provisional: abstract only".

What it never does
  * It does not store, commit or publish the PDF or its text. Cards keep only the extracted
    facts and short supporting quotes (about 200 characters each), as they already do.
  * It does not download anything. Library licences usually forbid automated bulk downloading
    (systematic scraping can get an institution's access suspended), so PDFs are added one at a
    time by a person who has the right to read them.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from leptokurtic.catalog import Catalog
from leptokurtic.extract import heuristic, llm
from leptokurtic.score import score
from leptokurtic.triage import triage

MAX_SNIPPET = 220


def pdf_text(path: str | Path) -> tuple[str, int]:
    try:
        from pypdf import PdfReader
    except ImportError as e:  # optional dependency
        raise RuntimeError("install the PDF extra: pip install 'theleptokurtic[pdf]'") from e
    reader = PdfReader(str(path))
    pages = [(pg.extract_text() or "") for pg in reader.pages]
    return "\n".join(pages), len(pages)


def strip_references(text: str) -> str:
    """Cut the bibliography so citation years and page numbers are not mistaken for results."""
    hits = list(re.finditer(r"\n\s*(references|bibliography|works cited)\s*\n", text, re.I))
    m = hits[-1] if hits else None
    if m and m.start() > 0.5 * len(text):
        return text[: m.start()]
    return text


def add_fulltext(cat: Catalog, card_id: str, pdf: str | Path | None, text: str | None = None,
                 source: str = "PDF provided by a licensed reader", pages: int | None = None) -> dict:
    card = next((c for c in cat.cards if c.id == card_id), None)
    if card is None:
        raise KeyError(f"no card with id {card_id!r}")
    if text is None:
        text, pages = pdf_text(pdf)
    body = " ".join(strip_references(text).split())       # cut references first, while line breaks still exist
    if len(body) < 2000:
        raise ValueError("very little text extracted: is this a scanned PDF? Run OCR first.")
    tmp = card.paper.model_copy(update={"abstract": body, "comment": card.paper.comment})
    x = llm.refine(tmp, heuristic.extract(tmp))
    for name in type(x).model_fields:
        ev = getattr(x, name)
        if hasattr(ev, "snippet") and ev.snippet and len(ev.snippet) > MAX_SNIPPET:
            ev.snippet = ev.snippet[:MAX_SNIPPET].rstrip() + "…"
    x.families = sorted(set(x.families) | set(card.extraction.families))
    x.summary = x.summary or card.extraction.summary
    x.text_basis = "full_text"
    card.extraction = x
    card.triage = triage(card.paper)
    card.score = score(card.paper, x, card.triage)
    card.fulltext = {"added": date.today().isoformat(), "source": source,
                     "pages": pages, "characters_read": len(body)}
    card.last_updated = date.today()
    cat.save_card(card)
    return {"id": card.id, "grade": card.score.grade, "score": card.score.total, "coverage": card.score.coverage}
