import json
from datetime import date

from leptokurtic.discover.arxiv import parse_feed
from leptokurtic.discover.openalex import parse_work, rebuild_abstract
from leptokurtic.schema import Source


def test_arxiv_feed_parses_all_fields(fix):
    papers, total = parse_feed((fix / "arxiv_seed_2026-12-16.xml").read_bytes())
    assert total == 128 and len(papers) == 20
    vix = next(p for p in papers if p.source_id == "2103.02016v3")
    assert vix.title == "Trading Signals In VIX Futures"
    assert vix.authors[0] == "M. Avellaneda" and vix.published == date(2021, 3, 2)
    assert vix.abstract_license == "CC0" and vix.source == Source.ARXIV
    assert vix.key == "arxiv:2103.02016"                       # version stripped for dedup
    sel = next(p for p in papers if p.source_id == "2110.14914v2")
    assert sel.doi == "10.1145/3490354.3494379" and sel.key.startswith("doi:")
    news = next(p for p in papers if p.source_id == "2010.12002v1")
    assert "S&P 500" in news.abstract and "\\&" not in news.abstract   # arXiv's escaped ampersand cleaned


def test_openalex_rebuilds_abstract_and_keeps_it_private(fix):
    w = json.loads((fix / "openalex_sample.json").read_text())["results"][0]
    p = parse_work(w)
    assert p.source_id == "W2972940529" and p.venue == "Journal of Futures Markets"
    assert "abdc-a" in p.venue_lists and p.abstract.startswith("This study examines the time")
    assert p.abstract_license is None                          # never republished


def test_rebuild_abstract_orders_by_position():
    assert rebuild_abstract({"b": [1], "a": [0], "c": [2]}) == "a b c"
    assert rebuild_abstract(None) == ""
