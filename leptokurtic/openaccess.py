"""Step 1 of the full-text ladder: legal open-access copies, read automatically every day.

For each card still assessed from its abstract only, look for a free, legal copy:
  1. arXiv (the PDF of the arXiv preprint itself)
  2. OpenAlex `open_access.oa_url` / location `pdf_url` (stored on the card at discovery)
  3. Unpaywall (https://unpaywall.org): best open-access location for the DOI
     (needs LEPTO_CONTACT_EMAIL, which Unpaywall requires as a polite identifier)

The PDF is downloaded into memory, its text extracted, the facts re-extracted and the card
rescored (see fulltext.add_fulltext). The PDF and its text are then discarded: nothing but the
facts and short quotes is stored. Downloads are polite: identified user agent, one request at a
time with spacing, a size cap, and a daily limit.
"""

from __future__ import annotations

import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from leptokurtic.catalog import Catalog
from leptokurtic.discover.base import USER_AGENT, HttpClient
from leptokurtic.fulltext import add_fulltext

MAX_PDF_BYTES = 25 * 1024 * 1024


def unpaywall_pdf(doi: str, client: HttpClient) -> str | None:
    email = os.getenv("LEPTO_CONTACT_EMAIL")
    if not email or not doi:
        return None
    doi = doi.lower().replace("https://doi.org/", "")
    try:
        data = client.get_json(f"https://api.unpaywall.org/v2/{urllib.parse.quote(doi)}", {"email": email})
    except Exception:
        return None
    best = data.get("best_oa_location") or {}
    return best.get("url_for_pdf") or None


def candidate_urls(card, client: HttpClient) -> list[tuple[str, str]]:
    """(url, label) pairs, most trustworthy first. Only open-access sources."""
    p = card.paper
    out: list[tuple[str, str]] = []
    if p.source.value == "arxiv" and p.pdf_url:
        out.append((p.pdf_url, "arXiv preprint"))
    if p.pdf_url and p.source.value == "openalex":
        out.append((p.pdf_url, "open-access copy listed by OpenAlex"))
    up = unpaywall_pdf(p.doi, client) if p.doi else None
    if up:
        out.append((up, "open-access copy found by Unpaywall"))
    seen, uniq = set(), []
    for u, label in out:
        if u not in seen:
            seen.add(u)
            uniq.append((u, label))
    return uniq


def fetch_pdf_text(url: str) -> tuple[str, int]:
    from pypdf import PdfReader

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf"})
    with urllib.request.urlopen(req, timeout=60) as r:
        ctype = r.headers.get("Content-Type", "")
        data = r.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise ValueError("PDF larger than the 25 MB cap")
    if "pdf" not in ctype.lower() and not data.startswith(b"%PDF"):
        raise ValueError(f"not a PDF ({ctype or 'unknown type'})")
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((pg.extract_text() or "") for pg in reader.pages), len(reader.pages)


def run(catalog_dir: str = "catalog", limit: int = 25) -> list[dict]:
    """Upgrade up to `limit` abstract-only cards from open-access full text. Returns a log."""
    cat = Catalog(catalog_dir)
    client = HttpClient(min_interval=3.1)        # arXiv asks for >= 3 s between requests
    todo = [c for c in cat.cards if c.extraction.text_basis == "abstract" and not c.fulltext
            and not (c.verification or {}).get("oa_checked_none")]
    todo.sort(key=lambda c: (-(c.paper.cited_by or 0), -c.score.total))
    log = []
    for card in todo[:limit]:
        entry = {"id": card.id, "status": "no open-access copy"}
        for url, label in candidate_urls(card, client):
            try:
                text, pages = fetch_pdf_text(url)
                r = add_fulltext(cat, card.id, None, text=text, source=f"{label}: {url}", pages=pages)
                entry = {"id": card.id, "status": "upgraded", "source": label, **r}
                break
            except (urllib.error.URLError, ValueError, Exception) as e:  # try the next source
                entry["last_error"] = f"{label}: {type(e).__name__}: {str(e)[:120]}"
        if entry["status"] != "upgraded":
            card.verification = {**(card.verification or {}), "oa_checked_none": True}
            cat.save_card(card)
            cat.event("fulltext_unavailable", card, detail=entry.get("last_error", "no open-access copy listed"))
        log.append(entry)
    return log


if __name__ == "__main__":
    print(json.dumps(run(), indent=1))
