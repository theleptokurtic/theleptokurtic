import json

from leptokurtic.catalog import Catalog
from leptokurtic.discover.arxiv import parse_feed
from leptokurtic.site.build import build


def test_ingest_dedups_and_logs_rejections(tmp_path, fix):
    cat = Catalog(tmp_path / "cat")
    papers, _ = parse_feed((fix / "arxiv_seed_2026-12-16.xml").read_bytes())
    outcomes = [cat.ingest(p)[0] for p in papers]
    assert outcomes.count("rejected") == 3 and outcomes.count("added") == 17
    again = [cat.ingest(p)[0] for p in papers]                 # second run: no duplicates
    assert again.count("added") == 0 and again.count("skipped_rejected") == 3
    reloaded = Catalog(tmp_path / "cat")
    assert len(reloaded.cards) == 17 and all(reloaded.known(p.key) for p in papers)


def test_site_builds_and_hides_non_cc0_abstracts(tmp_path, fix):
    cat = Catalog(tmp_path / "cat")
    for p in parse_feed((fix / "arxiv_seed_2026-12-16.xml").read_bytes())[0]:
        cat.ingest(p)
    n = build(catalog_dir=str(tmp_path / "cat"), out_dir=str(tmp_path / "site"))
    site = tmp_path / "site"
    assert n >= 21 and (site / "index.html").exists() and (site / "CNAME").read_text().strip() == "theleptokurtic.com"
    data = json.loads((site / "catalog.json").read_text())
    assert len(data["papers"]) == 17 and {"id", "grade", "score", "stage"} <= set(data["papers"][0])
    page = (site / "paper" / f"{data['papers'][0]['id']}.html").read_text()
    assert "data-pagefind-body" in page and "Credibility score" in page
