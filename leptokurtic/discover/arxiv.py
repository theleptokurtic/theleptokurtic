"""arXiv discovery via the public Atom API (export.arxiv.org/api/query).

arXiv metadata, including abstracts, is released under CC0, so abstracts from this
source may be republished on the site.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import date

from leptokurtic.discover.base import HttpClient
from leptokurtic.schema import RawPaper, Source

API = "https://export.arxiv.org/api/query"
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
    "os": "http://a9.com/-/spec/opensearch/1.1/",
}


def _text(el: ET.Element | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(el.text or "")).strip() if el is not None else ""


def parse_feed(xml_bytes: bytes | str) -> tuple[list[RawPaper], int]:
    """Parse an arXiv Atom feed into RawPaper records. Returns (papers, total_results)."""
    root = ET.fromstring(xml_bytes)
    total_el = root.find("os:totalResults", NS)
    total = int(total_el.text) if total_el is not None and total_el.text else 0
    papers: list[RawPaper] = []
    for e in root.findall("a:entry", NS):
        raw_id = _text(e.find("a:id", NS))
        if "/abs/" not in raw_id:          # error entries have no abs link
            continue
        arxiv_id = raw_id.split("/abs/")[1]
        pdf = next((ln.get("href") for ln in e.findall("a:link", NS) if ln.get("title") == "pdf"), None)
        published = _text(e.find("a:published", NS))[:10]
        papers.append(
            RawPaper(
                source=Source.ARXIV,
                source_id=arxiv_id,
                title=_text(e.find("a:title", NS)),
                abstract=_text(e.find("a:summary", NS)).replace("\\&", "&"),
                authors=[_text(a.find("a:name", NS)) for a in e.findall("a:author", NS)],
                published=date.fromisoformat(published) if published else None,
                doi=_text(e.find("arxiv:doi", NS)) or None,
                url=f"https://arxiv.org/abs/{arxiv_id}",
                pdf_url=pdf,
                venue=None,
                venue_type="repository",
                journal_ref=_text(e.find("arxiv:journal_ref", NS)) or None,
                categories=[c.get("term", "") for c in e.findall("a:category", NS)],
                comment=_text(e.find("arxiv:comment", NS)) or None,
                abstract_license="CC0",
            )
        )
    return papers, total


def search(query: str, max_results: int = 200, page_size: int = 100,
           client: HttpClient | None = None) -> Iterator[RawPaper]:
    """Yield papers for an arXiv search_query, newest first, paging politely (3 s spacing)."""
    client = client or HttpClient(min_interval=3.1)
    start = 0
    while start < max_results:
        n = min(page_size, max_results - start)
        params = {"search_query": query, "start": start, "max_results": n,
                  "sortBy": "submittedDate", "sortOrder": "descending"}
        papers, total = parse_feed(client.get(API, params))
        yield from papers
        start += n
        if not papers or start >= total:
            break
