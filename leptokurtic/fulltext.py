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
    before = (card.score.grade, card.score.coverage, card.score.total)
    card.extraction = x
    if card.paper.abstract:
        # Re-check scope only when the abstract is stored. Publisher abstracts are not (licence), and judging those
        # papers from the title alone wrongly rejected good ones, so their ingest-time decision stands.
        card.triage = triage(card.paper)
    card.score = score(card.paper, x, card.triage)
    card.fulltext = {"added": date.today().isoformat(), "source": source,
                     "pages": pages, "characters_read": len(body)}
    card.last_updated = date.today()
    cat.save_card(card)
    cat.event("fulltext_added" if source.startswith("PDF provided") else "fulltext_read", card,
              detail=f"{source[:120]} · {pages or '?'} pages · grade {before[0]}→{card.score.grade}, "
                     f"score {before[2]:.0f}→{card.score.total:.0f}, "
                     f"facts found {before[1]:.0%}→{card.score.coverage:.0%}")
    return {"id": card.id, "grade": card.score.grade, "score": card.score.total, "coverage": card.score.coverage}


DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)
ARXIV_RE = re.compile(r"arxiv[:\s/]*(\d{4}\.\d{4,5})", re.I)


def match_card(cat: Catalog, text: str, filename: str = ""):
    """Which catalog card is this PDF? Tries, in order: file named <card-id>.pdf, a DOI or arXiv id printed in the
    first pages, then the paper's title appearing near the top of the text. Returns (card, how) or (None, reason)."""
    from leptokurtic.schema import normalize_doi, normalize_title

    by_id = {c.id: c for c in cat.cards}
    stem = Path(filename).stem
    if stem in by_id:
        return by_id[stem], "file name"
    keys = {}
    for c in cat.cards:
        for k in [c.key, *c.aliases]:
            keys[k] = c
    # Journals often name the file after the end of the DOI ("1176991887.pdf" = 10.1214/aop/1176991887)
    if len(stem) >= 6 and re.search(r"\d{3}", stem):
        ends = {c.id: c for k, c in keys.items()
                if k.startswith("doi:") and re.search(rf"[/.]{re.escape(stem.lower())}$", k)}
        if len(ends) == 1:
            return next(iter(ends.values())), f"file name = end of DOI ({stem})"
    head = text[:15000]
    for m in DOI_RE.finditer(head):
        doi = normalize_doi(m.group(1).rstrip(".,;)]"))
        if "doi:" + doi in keys:
            return keys["doi:" + doi], f"DOI {doi}"
    for m in ARXIV_RE.finditer(head):
        if "arxiv:" + m.group(1) in keys:
            return keys["arxiv:" + m.group(1)], f"arXiv {m.group(1)}"
    top = " " + normalize_title(text[:4000]) + " "
    first = " " + normalize_title(text[:600]) + " "        # short titles must sit right at the top of page 1
    hits = []
    for c in cat.cards:
        t = normalize_title(c.paper.title)
        if (len(t) >= 20 and f" {t} " in top) or (len(t) >= 10 and len(t.split()) >= 2 and f" {t} " in first):
            hits.append(c)
    if hits:
        best = max(hits, key=lambda c: len(c.paper.title))
        return best, "title"
    return None, "no DOI, arXiv id or catalog title found in the first pages"


def add_fulltext_dir(cat: Catalog, folder: str | Path, dry_run: bool = False) -> list[dict]:
    """Re-assess every catalog paper whose PDF is in `folder` (PDFs you are licensed to read, any file names).
    Reads each PDF locally; stores and publishes nothing but the extracted facts and short quotes."""
    log = []
    groups: dict[str, list] = {}          # card id -> [(pdf, text, pages, how)]; a paper and its supplement go together
    cards = {}
    for pdf in sorted(Path(folder).glob("*.pdf")):
        try:
            text, pages = pdf_text(pdf)
        except Exception as e:
            log.append({"file": pdf.name, "status": f"unreadable: {e}"})
            continue
        card, how = match_card(cat, text, pdf.name)
        if card is None:
            log.append({"file": pdf.name, "status": "no match", "why": how})
            continue
        cards[card.id] = card
        groups.setdefault(card.id, []).append((pdf, text, pages, how))
    for cid, files in groups.items():
        card = cards[cid]
        files.sort(key=lambda f: -len(f[1]))   # main paper (longest text) first, then appendices / supplements
        names = " + ".join(f[0].name for f in files)
        entry = {"file": names, "id": cid, "matched_by": files[0][3], "before": card.score.grade,
                 "before_coverage": card.score.coverage, "files": len(files)}
        if dry_run:
            log.append({**entry, "status": "would add"})
            continue
        # Each file's references are cut separately, so a supplement's bibliography cannot hide the main text.
        text = "\n\n".join(strip_references(f[1]) for f in files)
        pages = sum(f[2] or 0 for f in files) or None
        try:
            r = add_fulltext(cat, cid, None, text=text, pages=pages)
            log.append({**entry, "status": "added", "after": r["grade"], "after_coverage": r["coverage"],
                        "score": r["score"]})
        except Exception as e:
            log.append({**entry, "status": f"skipped: {e}"})
    return log
