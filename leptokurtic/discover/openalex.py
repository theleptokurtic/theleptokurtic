"""OpenAlex discovery (api.openalex.org/works): journals, SSRN, NBER and other venues.

OpenAlex abstracts come from publishers as an inverted index. We rebuild them for
triage and scoring, but do NOT republish them (abstract_license stays None); the site
shows our own extracted fields and links to the source instead.

Set OPENALEX_API_KEY if you have one; LEPTO_CONTACT_EMAIL is sent as `mailto` for the
polite pool.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date

from leptokurtic.discover.base import HttpClient
from leptokurtic.schema import RawPaper, Source

API = "https://api.openalex.org/works"
SELECT = ("id,doi,display_name,publication_year,publication_date,authorships,primary_location,"
          "cited_by_count,open_access,type,abstract_inverted_index")


def rebuild_abstract(inverted: dict[str, list[int]] | None) -> str:
    if not inverted:
        return ""
    slots: dict[int, str] = {}
    for word, positions in inverted.items():
        for p in positions:
            slots[p] = word
    return " ".join(slots[i] for i in sorted(slots))


def parse_work(w: dict) -> RawPaper:
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    pub = w.get("publication_date")
    oa = w.get("open_access") or {}
    return RawPaper(
        source=Source.OPENALEX,
        source_id=w["id"].rsplit("/", 1)[-1],
        title=w.get("display_name") or "",
        abstract=rebuild_abstract(w.get("abstract_inverted_index")),
        authors=[(a.get("author") or {}).get("display_name", "") for a in w.get("authorships", [])],
        published=date.fromisoformat(pub) if pub else None,
        doi=w.get("doi"),
        url=loc.get("landing_page_url") or w.get("doi") or w["id"],
        pdf_url=loc.get("pdf_url") or oa.get("oa_url"),
        venue=src.get("display_name"),
        venue_type=src.get("type"),
        venue_lists=list(src.get("listed_in") or []),
        cited_by=w.get("cited_by_count"),
        abstract_license=None,
    )


def search(query: str | None, max_results: int = 200, from_year: int | None = None,
           client: HttpClient | None = None, extra_filter: str | None = None,
           sort: str | None = None) -> Iterator[RawPaper]:
    """Yield works matching `query` (title/abstract search), most relevant first, cursor-paged.

    `extra_filter` narrows to one journal ("primary_location.source.id:S5353659") or one firm's authors
    ("raw_affiliation_strings.search:AQR Capital Management", "authorships.institutions.id:I4210139661");
    `query` may then be None to take every new paper, newest first via `sort`.
    """
    client = client or HttpClient(min_interval=0.2)
    filters = ["type:article|preprint", "has_abstract:true"]
    if from_year:
        filters.append(f"from_publication_date:{from_year}-01-01")
    if extra_filter:
        filters.append(extra_filter)
    params = {"filter": ",".join(filters), "per-page": 100, "select": SELECT, "cursor": "*"}
    if query:
        params["search"] = query
    if sort:
        params["sort"] = sort
    if os.getenv("OPENALEX_API_KEY"):
        params["api_key"] = os.environ["OPENALEX_API_KEY"]
    if os.getenv("LEPTO_CONTACT_EMAIL"):
        params["mailto"] = os.environ["LEPTO_CONTACT_EMAIL"]
    seen = 0
    while seen < max_results:
        data = client.get_json(API, params)
        results = data.get("results", [])
        for w in results:
            yield parse_work(w)
            seen += 1
            if seen >= max_results:
                return
        cursor = (data.get("meta") or {}).get("next_cursor")
        if not results or not cursor:
            return
        params["cursor"] = cursor
