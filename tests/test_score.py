from leptokurtic.extract.heuristic import extract
from leptokurtic.schema import Evidence, Extraction, RawPaper, Source
from leptokurtic.score import grade_for, score
from leptokurtic.triage import triage


def _paper(**kw):
    return RawPaper(source=Source.OPENALEX, source_id="W1", title="t", **kw)


def test_unknown_scores_zero_and_is_flagged():
    p = _paper()
    s = score(p, Extraction(), triage(p))
    assert s.total == 2 and s.grade == "E"           # only the preprint floor
    assert "low_coverage" in s.flags and s.coverage == 0


def test_strong_paper_reaches_A():
    x = Extraction(t_stat=Evidence(value=3.4, snippet="t"), sample_years=Evidence(value=50.0, snippet="s"),
                   walk_forward=Evidence(value=True), multiple_testing=Evidence(value=True),
                   transaction_costs=Evidence(value=True), capacity=Evidence(value=True),
                   code_url=Evidence(value="https://github.com/x/y"), data_public=Evidence(value=True),
                   text_basis="full_text")
    p = _paper(venue="Journal of Finance", venue_type="journal", venue_lists=["abdc-a*"])
    s = score(p, x, triage(p))
    assert s.total == 100 and s.grade == "A" and s.coverage == 1


def test_implied_t_from_sharpe_and_years():
    x = Extraction(sharpe=Evidence(value=0.6, snippet="s"), sample_years=Evidence(value=30.0, snippet="y"))
    comp = score(_paper(), x, triage(_paper())).components[0]
    assert comp.points == 25 and "implied t" in comp.reason          # 0.6 * sqrt(30) = 3.29


def test_flexible_model_short_sample_penalty(seed_papers):
    p = seed_papers["2103.02016"]
    s = score(p, extract(p), triage(p))
    assert any(pen.name == "Overfitting risk" for pen in s.penalties)


def test_grade_cutoffs():
    assert [grade_for(v) for v in (70, 69.9, 55, 40, 25, 0)] == ["A", "B", "B", "C", "D", "E"]


def test_scoring_is_deterministic(seed_papers):
    p = seed_papers["2611.05310"]
    assert score(p, extract(p), triage(p)) == score(p, extract(p), triage(p))
