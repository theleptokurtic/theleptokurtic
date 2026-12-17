from leptokurtic.external import oxfordstrat as ox


def test_listing_parses_titles_tests_and_ratings(fix):
    rs = ox.parse_resources((fix / "oxfordstrat_resources_2026-12-16.html").read_text(encoding="utf-8"))
    strategies = [r for r in rs if r.section == "strategy"]
    assert len(strategies) == 102 and sum(r.section == "indicator" for r in rs) == 3
    ratings = {}
    for r in strategies:
        ratings[r.rating] = ratings.get(r.rating, 0) + 1
    assert ratings == {"C": 66, "D": 28, "B": 5, None: 3}
    gap = next(r for r in rs if r.url.endswith("/gap-pattern/"))
    assert (gap.title, gap.test, gap.rating) == ("Gap Pattern – Type A", "Filter & Exit", "B")
    assert len({r.id for r in rs}) == len(rs)                   # duplicate URLs get unique ids


def test_detail_page_facts_and_our_summary(fix):
    base = ox.ExternalReview(id="oxfordstrat-gap-pattern", title="Gap Pattern – Type A", test="Filter & Exit",
                             url="https://oxfordstrat.com/trading-strategies/gap-pattern/")
    r = ox.parse_detail((fix / "oxfordstrat_detail_gap-pattern.html").read_text(encoding="utf-8"), base)
    assert (r.data_start, r.data_end, r.data_years) == (1980, 2015, 35.0)
    assert r.costs_tested == "$50 round turn" and r.sensitivity_points == 50 * 50
    assert r.rating == "B" and r.platform == "MATLAB®" and r.oos_reported is False
    assert "Dahlquist & Bauer (2012)" in r.summary and "rating B" in r.summary
    assert r.copyright.startswith("Copyright ©")


def test_rank_puts_rating_first_then_evidence():
    a = ox.ExternalReview(id="a", title="a", url="u", rating="C", data_years=40, costs_tested="$50")
    b = ox.ExternalReview(id="b", title="b", url="u", rating="B")
    c = ox.ExternalReview(id="c", title="c", url="u", rating="C", data_years=10)
    assert [r.id for r in ox.rank([a, b, c])] == ["b", "a", "c"]
