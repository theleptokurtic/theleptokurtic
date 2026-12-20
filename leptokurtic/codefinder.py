"""Find code on GitHub that implements a catalog paper (daily, automatic).

Strategy, strongest evidence first:
  * a repository whose README cites the paper's arXiv id or DOI  -> "strong" match
  * a repository whose name/description/README contains the exact paper title -> "title" match
Strong matches count as code availability in the score (Evidence method "github-search",
with the README citation as the quote). Title matches are listed as "possible code" only and
do not change the score until a person confirms them.

Uses the GitHub REST search API. In GitHub Actions the built-in GITHUB_TOKEN is enough;
locally set GITHUB_TOKEN to avoid the low anonymous rate limit.
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import date

from leptokurtic.catalog import Catalog
from leptokurtic.discover.base import USER_AGENT
from leptokurtic.schema import Evidence

API = "https://api.github.com/search/repositories"


def _search(q: str) -> list[dict]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    if os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    url = f"{API}?{urllib.parse.urlencode({'q': q, 'sort': 'stars', 'per_page': 5})}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return json.loads(r.read()).get("items", [])


def identifiers(card) -> list[str]:
    p = card.paper
    ids = []
    if p.source.value == "arxiv":
        ids.append(re.sub(r"v\d+$", "", p.source_id))
    if p.doi:
        ids.append(p.doi.lower().replace("https://doi.org/", ""))
    return ids


def find_for_card(card, search=_search) -> list[dict]:
    found, seen = [], set()
    for ident in identifiers(card):
        for repo in search(f'"{ident}" in:readme'):
            if repo["html_url"] not in seen:
                seen.add(repo["html_url"])
                found.append({"url": repo["html_url"], "stars": repo.get("stargazers_count", 0),
                              "match": "strong", "evidence": f"README of {repo['full_name']} cites {ident}"})
    title = re.sub(r"[\"\\]", "", card.paper.title)[:120]
    if len(title.split()) >= 4:
        for repo in search(f'"{title}" in:name,description,readme'):
            if repo["html_url"] not in seen:
                seen.add(repo["html_url"])
                found.append({"url": repo["html_url"], "stars": repo.get("stargazers_count", 0),
                              "match": "title", "evidence": f"{repo['full_name']} mentions the paper's title"})
    return found


def run(catalog_dir: str = "catalog", limit: int = 30, search=_search) -> list[dict]:
    """Search GitHub for up to `limit` cards without known code. Returns a log."""
    from leptokurtic.score import score

    cat = Catalog(catalog_dir)
    todo = [c for c in cat.cards if not c.extraction.code_url.value
            and (c.verification or {}).get("code_checked") != date.today().isoformat()]
    log = []
    for card in todo[:limit]:
        try:
            hits = find_for_card(card, search)
        except Exception as e:                       # rate limit or network: stop politely
            log.append({"id": card.id, "status": f"stopped: {type(e).__name__}"})
            break
        card.verification = {**(card.verification or {}), "code_checked": date.today().isoformat(),
                             "code_candidates": hits[:5]}
        strong = [h for h in hits if h["match"] == "strong"]
        if strong:
            best = max(strong, key=lambda h: h["stars"])
            card.extraction.code_url = Evidence(value=best["url"], snippet=best["evidence"], method="github-search")
            card.score = score(card.paper, card.extraction, card.triage)
        cat.save_card(card)
        if hits:
            top = max(hits, key=lambda h: (h["match"] == "strong", h["stars"]))
            cat.event("code_found", card, detail=f"{len(strong)} strong, {len(hits) - len(strong)} possible match(es); "
                                                 f"best: {top['url']}")
        log.append({"id": card.id, "strong": len(strong), "possible": len(hits) - len(strong)})
    return log
