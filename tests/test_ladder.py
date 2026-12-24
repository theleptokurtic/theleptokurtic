"""Full-text ladder: open-access finder, code finder, verified submissions, Paper → Python."""

import ast
import json

import pytest

from leptokurtic import codefinder, openaccess
from leptokurtic.catalog import Catalog
from leptokurtic.discover.arxiv import parse_feed
from leptokurtic.fulltext import add_fulltext
from leptokurtic.submissions import apply, check, parse_issue_form, report

FULL_TEXT = (
    "We test a time-series momentum rule on US equity index futures. Our sample runs from 1990 to 2020. "
    "We hold out the final ten years as an out-of-sample period and use a walk-forward re-estimation. "
    "After transaction costs of 5 bps per trade the strategy earns an annualized Sharpe ratio of 0.85 "
    "with a t-statistic of 3.4. We apply the deflated Sharpe ratio to control for multiple testing. "
    "Code is available at https://github.com/example/tsmom. "
    + "The portfolio is rebalanced monthly and positions are scaled to a constant ex-ante volatility. " * 30
    + "\nReferences\nMoskowitz, T., Ooi, Y. H., Pedersen, L. H. (2012). Time series momentum.\n")


@pytest.fixture
def cat(tmp_path, fix):
    c = Catalog(tmp_path / "cat")
    for p in parse_feed((fix / "arxiv_seed_2026-12-16.xml").read_bytes())[0]:
        c.ingest(p)
    return c


def _abstract_card(cat):
    return next(c for c in cat.cards if c.extraction.text_basis == "abstract")


# ------------------------------------------------------------------ full text and open access

def test_add_fulltext_upgrades_and_stores_no_text(cat):
    card = _abstract_card(cat)
    before = card.score.total
    r = add_fulltext(cat, card.id, None, text=FULL_TEXT, source="unit test", pages=3)
    after = next(c for c in Catalog(cat.root).cards if c.id == card.id)
    assert after.extraction.text_basis == "full_text" and after.score.total > before
    assert after.extraction.sharpe.value == 0.85 and after.fulltext["source"] == "unit test"
    raw = (cat.root / "cards" / f"{card.id}.json").read_text() if (cat.root / "cards").exists() else ""
    assert "Moskowitz" not in raw                        # the text itself is never persisted
    assert r["grade"] in "ABCDE"


def test_fulltext_dir_reads_a_paper_and_its_supplement_together(cat, tmp_path, monkeypatch):
    """A supplement matched to the same paper must add to the main text, not replace it (it used to overwrite)."""
    from leptokurtic import fulltext

    card = _abstract_card(cat)
    folder = tmp_path / "inbox"
    folder.mkdir()
    (folder / "main.pdf").write_bytes(b"x")
    (folder / "supplement.pdf").write_bytes(b"x")
    supplement = "Online appendix. Table A1 reports robustness checks for alternative windows. " * 40
    texts = {"main.pdf": (FULL_TEXT, 30), "supplement.pdf": (supplement, 12)}
    monkeypatch.setattr(fulltext, "pdf_text", lambda p: texts[p.name])
    monkeypatch.setattr(fulltext, "match_card", lambda c, text, name="": (card, "test"))
    log = fulltext.add_fulltext_dir(cat, folder)
    assert len(log) == 1 and log[0]["files"] == 2 and log[0]["status"] == "added"
    after = next(c for c in Catalog(cat.root).cards if c.id == card.id)
    assert after.extraction.sharpe.value == 0.85          # the main paper's facts survive
    assert after.fulltext["pages"] == 42


def test_openaccess_run_upgrades_or_marks_checked(cat, monkeypatch):
    cards = [c for c in cat.cards if c.extraction.text_basis == "abstract"][:2]
    good, bad = cards[0].id, cards[1].id

    def fake_candidates(card, client):
        return [(f"https://example.org/{card.id}.pdf", "test copy")]

    def fake_fetch(url):
        if good in url:
            return FULL_TEXT, 4
        raise ValueError("not a PDF")

    monkeypatch.setattr(openaccess, "candidate_urls", fake_candidates)
    monkeypatch.setattr(openaccess, "fetch_pdf_text", fake_fetch)
    def two_cards(d):                                      # restrict each run to the two cards, read from disk
        c = Catalog(d)
        c._cards = {k: v for k, v in c._cards.items() if v.id in (good, bad)}
        return c

    monkeypatch.setattr(openaccess, "Catalog", two_cards)
    log = {e["id"]: e for e in openaccess.run(str(cat.root), limit=5)}
    assert log[good]["status"] == "upgraded" and log[bad]["status"] == "no open-access copy"
    reloaded = {c.id: c for c in Catalog(cat.root).cards}
    assert reloaded[good].fulltext["pages"] == 4
    assert reloaded[bad].verification["oa_checked_none"] is True
    # second run skips both: one has full text, the other is marked as checked
    assert openaccess.run(str(cat.root), limit=5) == []


def test_candidate_urls_prefers_arxiv_and_dedups(cat, monkeypatch):
    card = next(c for c in cat.cards if c.paper.pdf_url)
    monkeypatch.setattr(openaccess, "unpaywall_pdf", lambda doi, client: card.paper.pdf_url)
    urls = openaccess.candidate_urls(card, client=None)
    assert urls[0][0] == card.paper.pdf_url and len({u for u, _ in urls}) == len(urls)


# ------------------------------------------------------------------ code finder

def test_codefinder_strong_match_counts_title_match_does_not(cat):
    card = next(c for c in cat.cards if not c.extraction.code_url.value)
    other = next(c for c in cat.cards if not c.extraction.code_url.value and c.id != card.id)
    ident = codefinder.identifiers(card)[0]

    def fake_search(q):
        if ident in q:
            return [{"html_url": "https://github.com/a/impl", "full_name": "a/impl", "stargazers_count": 12}]
        if other.paper.title[:30] in q:
            return [{"html_url": "https://github.com/b/maybe", "full_name": "b/maybe", "stargazers_count": 1}]
        return []

    before = card.score.total
    log = {e["id"]: e for e in codefinder.run(str(cat.root), limit=100, search=fake_search)}
    assert log[card.id]["strong"] == 1
    got = {c.id: c for c in Catalog(cat.root).cards}
    assert got[card.id].extraction.code_url.value == "https://github.com/a/impl"
    assert got[card.id].extraction.code_url.method == "github-search" and got[card.id].score.total > before
    if len(other.paper.title.split()) >= 4:
        assert got[other.id].extraction.code_url.value is None          # title match is listed only
        assert got[other.id].verification["code_candidates"][0]["match"] == "title"
    # already checked today -> skipped
    assert all(e["id"] != card.id for e in codefinder.run(str(cat.root), limit=100, search=fake_search))


def test_codefinder_stops_politely_on_error(cat):
    def boom(q):
        raise OSError("rate limited")
    log = codefinder.run(str(cat.root), limit=5, search=boom)
    assert len(log) == 1 and log[0]["status"].startswith("stopped")


# ------------------------------------------------------------------ verified submissions

def _body(card_id, **kw):
    f = {"Card ID": card_id, "Your relationship to the paper": "I am an author of this paper",
         "Sharpe ratio (annualised, as reported)": "0.85",
         "Quote supporting the Sharpe ratio": '"the strategy earns an annualized Sharpe ratio of 0.85 after costs"',
         "t-statistic of the main result": "_No response_", "Quote supporting the t-statistic": "_No response_",
         "Test period start year": "1990", "Test period end year": "2020",
         "Quote supporting the test period": "our sample runs from 1990 to 2020",
         "Out-of-sample or walk-forward test?": "Yes, a hold-out out-of-sample period",
         "Quote supporting the out-of-sample answer": "we hold out the final ten years",
         "Are transaction costs included in the results?": "Yes",
         "Quote supporting the cost answer (ideally with the assumed cost, e.g. bps per trade)": "costs of 5 bps",
         "Link to code (GitHub, GitLab, journal replication package)": "https://github.com/example/tsmom",
         "Is the data publicly available?": "Not stated", "Anything else (optional)": "_No response_"}
    f.update(kw)
    return "\n\n".join(f"### {k}\n\n{v}" for k, v in f.items()) + "\n\n### Confirmation\n\n- [X] ok\n"


def test_parse_issue_form_reads_github_markdown():
    sub = parse_issue_form(_body("x"))
    assert sub["card_id"] == "x" and sub["sharpe"] == "0.85" and sub["t_stat"] == "" and sub["data_public"] == ""
    assert sub["sharpe_quote"].startswith("the strategy")              # surrounding quote marks stripped


def test_check_rejects_number_missing_from_quote_and_unknown_card(cat):
    card = cat.cards[0]
    errs, _ = check(parse_issue_form(_body(card.id, **{"Sharpe ratio (annualised, as reported)": "1.20"})), cat)
    assert any("does not appear" in e for e in errs)
    errs, _ = check(parse_issue_form(_body("no-such-card")), cat)
    assert any("No card" in e for e in errs)
    errs, _ = check(parse_issue_form(_body(card.id, **{"Test period start year": "2030"})), cat)
    assert any("years look wrong" in e for e in errs)
    text, ok = report(parse_issue_form(_body(card.id)), cat)
    assert ok and "✅" in text


def test_apply_marks_card_author_verified_and_rescores(cat):
    card = _abstract_card(cat)
    before = card.score.total
    r = apply(parse_issue_form(_body(card.id)), cat, issue=7, github_user="alice")
    got = next(c for c in Catalog(cat.root).cards if c.id == card.id)
    assert r["status"] == "author-verified" and got.verification["issue"] == 7 and got.verification["by"] == "alice"
    assert got.extraction.sharpe.method == "author" and got.extraction.sample_years.value == 30.0
    assert got.extraction.text_basis == "verified_submission" and got.score.total > before
    with pytest.raises(ValueError):
        apply(parse_issue_form(_body("no-such-card")), cat, issue=8, github_user="bob")


def test_issue_form_and_workflow_are_safe():
    from pathlib import Path

    import yaml

    from leptokurtic.submissions import FIELDS
    root = Path(__file__).resolve().parents[1]
    form = yaml.safe_load((root / ".github/ISSUE_TEMPLATE/submit-facts.yml").read_text())
    labels = {b["attributes"]["label"] for b in form["body"] if b.get("id")}
    assert set(FIELDS) <= labels                                       # parser and form stay in sync
    wf = (root / ".github/workflows/submissions.yml").read_text()
    for line in wf.splitlines():                                       # issue text only via env vars
        if "github.event.issue.body" in line:
            assert line.strip().startswith("BODY:")


# ------------------------------------------------------------------ site and notebook

def test_site_has_ladder_pages_and_badges(cat, tmp_path):
    from leptokurtic.site.build import build
    card = _abstract_card(cat)
    apply(parse_issue_form(_body(card.id)), cat, issue=7, github_user="alice")
    build(catalog_dir=str(cat.root), out_dir=str(tmp_path / "site"))
    site = tmp_path / "site"
    wanted = (site / "fulltext-wanted.html").read_text()
    assert "Full text wanted" in wanted and f"paper/{card.id}.html" not in wanted    # verified drops off
    assert "submit-facts.yml" in wanted
    page = (site / "paper" / f"{card.id}.html").read_text()
    assert "Author verified" in page and "Help improve this card" in page
    rows = {r["id"]: r for r in json.loads((site / "catalog.json").read_text())["papers"]}
    assert rows[card.id]["verified"] == "author-verified"
    nb = json.loads((site / "notebooks" / "paper_to_python.ipynb").read_text())
    assert nb["metadata"]["theleptokurtic"]["kind"] == "paper-to-python"
    assert "Paper → Python" in (site / "paper-to-python.html").read_text()


def test_paper_to_python_cells_parse_and_never_upload():
    from leptokurtic.byo_notebook import build_paper_to_python
    nb = build_paper_to_python("me/theleptokurtic")
    src = ["".join(c["source"]) if isinstance(c["source"], list) else c["source"] for c in nb["cells"]]
    for c, s in zip(nb["cells"], src, strict=True):
        if c["cell_type"] == "code":
            ast.parse("\n".join(ln for ln in s.splitlines() if not ln.startswith("%")))
    code = "\n".join(s for c, s in zip(nb["cells"], src, strict=True) if c["cell_type"] == "code")
    assert "requests.post" not in code and "urlopen" not in code      # nothing is sent anywhere by us
    assert "getpass" in code and "me/theleptokurtic" in code


def test_full_text_extraction_ignores_citations_and_cited_results():
    """Full papers are full of other papers' years and findings; those must not become this paper's facts."""
    from datetime import date

    from leptokurtic import taxonomy as tx
    from leptokurtic.extract.heuristic import _first, extract_sample

    filler = "We describe the construction of the anomaly portfolios in detail. " * 130     # make it full-text length
    text = ("We exclude the Pastor and Stambaugh (2003) liquidity beta and the Acharya and Pedersen (2005) betas. "
            "McLean and Pontiff (2016) report that anomaly returns decline out of sample. "
            "Bernard and Thomas [1989] document drift from 1971 to 1980. "
            "Rendleman, Jones, and Latan´e [1982] examine returns from 1971 to 1980; Foster [1984] too. "
            "Others use data for 178 firms for 1976 to 1986, Abarbanell and Bernard [1992] find drift. " + filler +
            "Our monthly sample runs from January 1967 to December 2014. Markets are efficient with respect to "
            "publicly available accounting information.")
    start, end, _ = extract_sample(text, date(2019, 1, 1))
    assert (start.value, end.value) == (1967, 2014)
    assert _first(text, tx.OOS_PATTERNS).value is None              # that finding is McLean and Pontiff's
    assert _first(text, tx.DATA_PUBLIC_PATTERNS).value is None      # efficiency wording, not open data
    s2, e2, _ = extract_sample("Related work (Hongler (2018), Song (2019)) studies kernels.", None)
    assert s2.value is None and e2.value is None


def test_extraction_skips_negated_claims_and_numbers_that_are_not_the_papers_sharpe():
    """Audit F5: mentioning a practice is not doing it, and not every number next to "Sharpe" is the result."""
    from leptokurtic import taxonomy as tx
    from leptokurtic.extract.heuristic import _first, extract_sharpe, extract_t_stat

    neg = ("We do not account for transaction costs and leave out-of-sample and walk-forward testing to future "
           "work. Our results may suffer from data-snooping bias.")
    for pats in (tx.OOS_PATTERNS, tx.MULTIPLE_TESTING_PATTERNS):
        assert _first(neg, pats).value is None
    assert _first("No strategy survives a deflated Sharpe ratio.", tx.MULTIPLE_TESTING_PATTERNS).value is True
    for text in ("the annualised Sharpe ratio\n4 Empirical results", "a Sharpe ratio 2 times higher than",
                 "Table 3 Sharpe ratios by decile", "the benchmark has a Sharpe ratio of 0.4 while ours"):
        assert extract_sharpe(text).value is None, text
    assert extract_sharpe("returns 7% on S&P 500 with Sharpe ratios of 1.62").value == 1.62
    assert extract_sharpe("an equal-market Sharpe ratio of 1.33").value == 1.33
    assert extract_t_stat("a t-statistic above 4 against the Fama-French model").value == 4.0
    assert extract_t_stat("we require a t-statistic above 3.0 for a factor").value is None


def test_a_competitors_sharpe_is_not_the_papers():
    from leptokurtic.extract.heuristic import extract_sharpe

    t = ("The closest competitors to image-based forecasts are TREND and WSTR, which achieve Sharpe ratios of 2.9. "
         "Long-short H-L strategies earn annualized Sharpe ratios of 7.2 for CNN models.")
    assert extract_sharpe(t).value == 7.2
    assert extract_sharpe("a Sharpe ratio of 2.51 versus -0.61 for momentum").value == 2.51


def test_full_text_sample_prefers_years_studied_merges_subperiods_and_skips_cutoffs():
    from datetime import date

    from leptokurtic import taxonomy as tx
    from leptokurtic.extract.heuristic import _first, extract_sample, extract_t_stat

    pad = " Filler about the method." * 400
    t = ("As our data demonstrate, in 2012–2013 there was a period of underperformance." + pad +
         " Returns were 518% over the years studied (2000–2014).")
    s, e, _ = extract_sample(t, date(2016, 1, 1))
    assert (s.value, e.value) == (2000, 2014)
    s, e, _ = extract_sample(pad + " We split the sample into two subperiods, namely, 1975 to 1989 and 1990 to 2002. ",
                             date(2007, 1, 1))
    assert (s.value, e.value) == (1975, 2002)
    assert extract_t_stat("t-statistics above 1.96 are generally significant").value is None
    assert _first("lower transaction costs (Anderson, Fornell, and Lehmann 1994).", tx.COST_PATTERNS).value is None
    assert _first("walk-forward across 65 out-of-sample months (August 2020 to December 2025).",
                  tx.OOS_PATTERNS).value is True


def test_costs_excluded_is_not_costs_included():
    from leptokurtic import taxonomy as tx
    from leptokurtic.extract.heuristic import _first

    for t in ("returns (trading costs excluded)", "returns gross of transaction costs",
              "returns before transaction costs"):
        assert _first(t, tx.COST_PATTERNS).value is None, t
    for t in ("returns before and after transaction costs", "net of transaction costs of 10 bps"):
        assert _first(t, tx.COST_PATTERNS).value is True, t


def test_full_text_facts_from_dec_24_papers():
    from leptokurtic.extract import heuristic as h
    pad = " Filler sentence about nothing in particular." * 200
    text = ("I assemble an annual time series of spreads on Dow Jones stocks from 1900 to 2000 and commissions." + pad
            + " Stoll and Reinganum (1993) collect data for 1980-1989. I use their 1980-1986 data to bridge the gap."
            + " He finds 0.31% for trades from January 1991 to March 1993 versus an estimate in this paper of 0.24%.")
    start, end, _ = h.extract_sample(text, None)
    assert (start.value, end.value) == (1900, 2000)
    caveat = ("We view it as a trade-off between the lower trading costs of longer horizons and timeliness. "
              "The hedge portfolios would expose investors to high trading costs in microcaps. "
              "Thompson, R. 2004. The impact of fair disclosure: Trading costs and information asymmetry.")
    assert h.extract_costs(caveat).value is None
    assert h.extract_costs("Returns are reported net of trading costs of 10 bps per side.").value is True
    assert h._first("Debt capacity and firm tangibility", h.tx.CAPACITY_PATTERNS).value is None
    faded = "The return falls from 1.9% (t-statistic = 4.4) before 2003 to 0.5% (t-statistic = 1.1) after 2003."
    assert h.extract_t_stat(faded).value == 1.1
    fm = h.extract_factor_model("The literature (Hou, Xue, and Zhang 2016) grows. We test the q-factor model here.")
    assert "q-factor" in fm.snippet


def test_pdf_named_after_end_of_doi_matches():
    from types import SimpleNamespace as NS

    from leptokurtic.fulltext import match_card
    a = NS(id="kurtz", key="doi:10.1214/aop/1176991887", aliases=[], paper=NS(title="Unique characterization"))
    b = NS(id="other", key="doi:10.1137/9111018", aliases=[], paper=NS(title="Something else entirely"))
    assert match_card(NS(cards=[a, b]), "scanned", "1176991887.pdf")[0] is a
    assert match_card(NS(cards=[a, b]), "scanned", "1111018.pdf")[0] is not b      # part of a number is not a match
