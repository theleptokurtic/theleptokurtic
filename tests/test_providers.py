"""Data-provider layer: OpenBB adapter with a fake openbb module (no network, no keys)."""

import sys
import types
from datetime import date

import pandas as pd
import pytest

from leptokurtic.data.providers import OpenBBProvider, get_provider, normalise_bars


def _fake_openbb(frame, seen):
    class Res:
        def to_df(self):
            return frame

    def historical(symbol, **kw):
        seen.update(kw, symbol=symbol)
        return Res()

    mod = types.ModuleType("openbb")
    mod.obb = types.SimpleNamespace(equity=types.SimpleNamespace(price=types.SimpleNamespace(historical=historical)))
    return mod


def test_openbb_provider_normalises_and_passes_source(monkeypatch):
    idx = pd.to_datetime(["2024-01-03", "2024-01-02", "2024-01-02"]).tz_localize("America/New_York")
    frame = pd.DataFrame({"Open": [2, 1, 1], "High": [3, 2, 2], "Low": [1, .5, .5], "Close": [2.5, 1.5, 1.6],
                          "Volume": [10, 20, 21]}, index=idx)
    seen = {}
    monkeypatch.setitem(sys.modules, "openbb", _fake_openbb(frame, seen))
    df = OpenBBProvider("tiingo").daily_bars("SPY", date(2024, 1, 1), date(2024, 1, 5))
    assert seen["provider"] == "tiingo" and seen["symbol"] == "SPY" and seen["interval"] == "1d"
    assert list(df.columns) == ["open", "high", "low", "close", "adj_close", "volume"]
    assert df.index.is_monotonic_increasing and df.index.tz is None and len(df) == 2
    assert df.loc["2024-01-02", "close"] == 1.6           # duplicate date: last value kept
    assert (df["adj_close"] == df["close"]).all()           # no adjusted column -> close


def test_normalise_bars_errors():
    with pytest.raises(LookupError):
        normalise_bars(pd.DataFrame(), "X")
    with pytest.raises(ValueError):
        normalise_bars(pd.DataFrame({"close": [1.0]}, index=pd.to_datetime(["2024-01-02"])), "X")


def test_registry_and_env(monkeypatch):
    monkeypatch.setenv("LEPTO_DATA_PROVIDER", "openbb")
    monkeypatch.setenv("LEPTO_OPENBB_PROVIDER", "FMP")
    p = get_provider()
    assert p.name == "openbb" and p.source == "fmp" and p.point_in_time is False


def test_openalex_bad_key_falls_back_to_no_key(monkeypatch, capsys):
    """A refused key must not lose the day's discovery: retry once without it, warn once."""
    import io
    import urllib.error

    from leptokurtic.discover import openalex

    monkeypatch.setenv("OPENALEX_API_KEY", "  bad-key\n")
    monkeypatch.setattr(openalex, "_KEY_REJECTED", False)
    calls = []

    class FakeClient:
        def get_json(self, url, params):
            calls.append(dict(params))
            if "api_key" in params:
                raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, io.BytesIO())
            return {"results": [], "meta": {}}

    assert list(openalex.search("momentum", client=FakeClient())) == []
    assert calls[0]["api_key"] == "bad-key"            # whitespace stripped before sending
    assert "api_key" not in calls[1]                    # retried without the key
    assert "refused OPENALEX_API_KEY" in capsys.readouterr().out
    list(openalex.search("value", client=FakeClient()))
    assert "api_key" not in calls[2]                    # later queries skip the bad key straight away


def test_fulltext_keeps_ingest_scope_when_abstract_not_stored(tmp_path):
    """Regression: reading a full text must not re-judge scope from the title alone (it rejected good papers)."""
    from datetime import date

    from leptokurtic.catalog import Catalog
    from leptokurtic.fulltext import add_fulltext
    from leptokurtic.schema import Decision, RawPaper, Source

    cat = Catalog(tmp_path / "cat")
    p = RawPaper(source=Source.OPENALEX, source_id="W1", title="Quality Minus Junk", doi="10.1/qmj",
                 abstract="We define a quality security as one that has characteristics that, all-else-equal, an "
                          "investor should be willing to pay a higher price for. A quality minus junk long-short "
                          "portfolio of US stocks earns significant risk-adjusted returns, 1957-2016.",
                 published=date(2018, 1, 1))
    outcome, card = cat.ingest(p)
    assert card.triage.decision != Decision.REJECT
    cat = Catalog(tmp_path / "cat")                     # reload: the publisher abstract was not stored
    assert cat.cards[0].paper.abstract == ""
    body = ("Quality minus junk. We test a long-short trading strategy on US stocks with CRSP data. " * 60)
    add_fulltext(cat, card.id, None, text=body, source="open-access copy")
    assert Catalog(tmp_path / "cat").cards[0].triage.decision == card.triage.decision


def test_duplicate_preprint_and_journal_version_merge(tmp_path):
    from datetime import date

    from leptokurtic.catalog import Catalog
    from leptokurtic.schema import RawPaper, Source

    abstract = ("We backtest a momentum trading strategy on US stocks (S&P 500, CRSP) and report out-of-sample "
                "Sharpe ratios and risk-adjusted returns after transaction costs.")
    cat = Catalog(tmp_path / "cat")
    a = RawPaper(source=Source.ARXIV, source_id="2501.00001v2", title="A Levered ETF Anomaly, Explained",
                 abstract=abstract, abstract_license="CC0", published=date(2025, 1, 2))
    b = RawPaper(source=Source.OPENALEX, source_id="W9", title="A levered ETF anomaly explained", abstract=abstract,
                 doi="10.1/jam.1", venue="Journal of Asset Management", venue_type="journal",
                 published=date(2026, 3, 1), cited_by=7)
    assert cat.ingest(a)[0] == "added"
    outcome, card = cat.ingest(b)
    assert outcome == "duplicate" and len(cat.cards) == 1
    assert card.paper.doi == "10.1/jam.1" and "Journal of Asset Management" in card.paper.journal_ref
    assert cat.known(b.key)                             # never re-ingested


def test_pdf_folder_matching_by_doi_arxiv_and_title(tmp_path):
    from datetime import date

    from leptokurtic.catalog import Catalog
    from leptokurtic.fulltext import match_card
    from leptokurtic.schema import RawPaper, Source

    abstract = ("We backtest a momentum trading strategy on US stocks (S&P 500, CRSP) and report out-of-sample "
                "Sharpe ratios and risk-adjusted returns after transaction costs.")
    cat = Catalog(tmp_path / "cat")
    cat.ingest(RawPaper(source=Source.OPENALEX, source_id="W1", title="Momentum Crashes in US Equity Markets",
                        doi="10.1016/j.jfineco.2016.09.001", abstract=abstract, published=date(2016, 1, 1)))
    cat.ingest(RawPaper(source=Source.ARXIV, source_id="2401.01234v1", title="Overnight Drift in S&P 500 Futures",
                        abstract=abstract, abstract_license="CC0", published=date(2024, 1, 1)))
    jfe = "Journal of Financial Economics ... https://doi.org/10.1016/j.jfineco.2016.09.001."
    c, how = match_card(cat, jfe, "x.pdf")
    assert c.paper.title.startswith("Momentum") and how.startswith("DOI")
    c, how = match_card(cat, "arXiv:2401.01234v1 [q-fin.TR] 3 Jan 2024 ...", "download (3).pdf")
    assert c.paper.title.startswith("Overnight") and how.startswith("arXiv")
    c, how = match_card(cat, "Some Header\nOVERNIGHT DRIFT IN S&P 500 FUTURES\nJane Doe", "paper.pdf")
    assert c is not None and how == "title"
    assert match_card(cat, "An unrelated paper about weather", "w.pdf")[0] is None


def test_finance_subject_gate():
    from datetime import date

    from leptokurtic.schema import RawPaper, Source
    from leptokurtic.triage import NOT_FINANCE, finance_subject, triage

    def oa(title, venue, abstract="", year=2020):
        return RawPaper(source=Source.OPENALEX, source_id="W1", title=title, authors=["A. Author"],
                        abstract=abstract, published=date(year, 1, 1), venue=venue, url="https://x")

    zoo = oa("Seasonal mortality in zoo ruminants", "Zoo Biology", "We study deaths of ruminants in zoos.")
    assert not finance_subject(zoo, zoo.abstract)
    assert triage(zoo).reasons == [NOT_FINANCE]
    # a finance journal keeps a title with no finance words
    assert finance_subject(oa("Flow", "Review of Financial Studies"))
    # a finance title keeps an off-field venue
    assert finance_subject(oa("Feature selection based index tracking", "Applied Soft Computing"))
    # pre-2000 foundations are kept before the gate
    shiryaev = oa("On optimum methods in quickest detection problems", "Theory of Probability", year=1963)
    assert triage(shiryaev).reasons[0].startswith("foundations")


def test_codegen_batch_names_match_runner(tmp_path, monkeypatch):
    monkeypatch.setenv("LEPTO_ALLOW_UNSANDBOXED_CODEGEN", "1")      # what the sandboxed job will set
    """Generated files use underscores; the verdict step must still find them by card id, and each paper is
    tried only once."""
    import shutil

    from leptokurtic import cli, codegen, runner
    from leptokurtic.catalog import Catalog
    from leptokurtic.extract import llm

    cat_dir = tmp_path / "catalog"
    shutil.copytree("catalog", cat_dir, ignore=shutil.ignore_patterns("metrics", "rejected.jsonl"))
    gen = tmp_path / "generated"
    gen.mkdir()
    monkeypatch.setattr(runner, "GENERATED", gen)
    monkeypatch.delenv("LEPTO_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert llm.enabled() and llm.provider() == "anthropic"
    code = ('```python\nimport pandas as pd\nfrom leptokurtic.strategy_base import BaseSignalGenerator\n\n'
            'class S(BaseSignalGenerator):\n    name = "t"\n    params = {"n": 20}\n'
            '    def calculate_indicators(self, df):\n        df["ma"] = df["close"].rolling(20).mean()\n'
            '        return df\n    def generate_entry_signals(self, df):\n'
            '        return (df["close"] > df["ma"]).astype(int)\n    def generate_exit_signals(self, df):\n'
            '        return df["close"] < df["ma"]\n```')
    monkeypatch.setattr(llm, "call_with_stop", lambda prompt, max_tokens=1200: (code, "end_turn"))
    real_generate = codegen.generate
    monkeypatch.setattr(codegen, "generate", lambda card: real_generate(card, out_dir=gen))
    picks = codegen.candidates(Catalog(cat_dir), 2, generated_dir=gen)
    assert picks, "expected at least one eligible paper"
    cli.generate_code(str(cat_dir), 2)
    found = runner.implemented({c.id for c in Catalog(cat_dir).cards})
    assert {c.id for c in picks} <= set(found)
    assert not ({c.id for c in picks} & {c.id for c in codegen.candidates(Catalog(cat_dir), 5, generated_dir=gen)})


def test_key_alone_does_not_switch_on_per_paper_ai(monkeypatch):
    from leptokurtic.extract import llm

    monkeypatch.delenv("LEPTO_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert llm.enabled() and not llm.extraction_enabled()      # capped code step only
    monkeypatch.setenv("LEPTO_LLM_PROVIDER", "anthropic")
    assert llm.extraction_enabled()                           # explicit opt-in


def test_weekly_digest_feed_has_only_complete_weeks():
    import xml.dom.minidom
    from datetime import date

    from leptokurtic.catalog import Catalog
    from leptokurtic.site.digest import atom_feed, weeks

    cards = [c.public_dict() for c in Catalog("catalog").cards]
    for d in cards:
        d["plain"] = []
    ws = weeks(cards, "catalog", today=date(2026, 12, 20))          # Sunday: the week is still running
    assert ws and not ws[0]["complete"]
    assert "<entry>" not in atom_feed(ws, "https://example.org", "T")
    ws = weeks(cards, "catalog", today=date(2026, 12, 21))
    feed = atom_feed(ws, "https://example.org", "T")
    xml.dom.minidom.parseString(feed)                                # well-formed
    assert feed.count("<entry>") == sum(w["complete"] for w in ws) >= 1
    assert "@" not in feed.split("<entry>")[0].replace("http", "")   # no email addresses anywhere in the header


def test_daily_picks_rules(tmp_path):
    import shutil
    from datetime import date

    from leptokurtic import picks
    from leptokurtic.catalog import Catalog

    cat_dir = tmp_path / "catalog"
    shutil.copytree("catalog", cat_dir, ignore=shutil.ignore_patterns("metrics", "daily_picks.json"))
    cards = [c.public_dict() for c in Catalog(cat_dir).cards]
    seen: set[str] = set()
    for day in range(21, 31):                                   # ten days in a row
        ids = picks.ensure_day(cat_dir, cards, date(2026, 12, day))
        assert 1 <= len(ids) <= 3 and not (set(ids) & seen)     # never repeats
        seen |= set(ids)
        chosen = [d for d in cards if d["id"] in ids]
        assert all(picks.eligible(d) for d in chosen)           # in scope and letter-graded only
        fams = [(d["extraction"]["families"] or ["other"])[0] for d in chosen]
        assert len(set(fams)) == len(fams)                      # one per family when possible
    again = picks.ensure_day(cat_dir, cards, date(2026, 12, 21))
    assert again == picks.load(cat_dir)["2026-12-21"]           # stored once, stable afterwards
    text = picks.post_text(date(2026, 12, 21), [d for d in cards if d["id"] in again],
                           "https://theleptokurtic.com/today.html")
    assert len(text) - len("https://theleptokurtic.com/today.html") + 23 <= picks.X_LIMIT
    assert "not advice" in text


def test_asset_version_changes_when_css_changes(tmp_path, monkeypatch):
    import shutil

    from leptokurtic.site import build

    static = tmp_path / "static"
    shutil.copytree(build.HERE / "static", static)
    monkeypatch.setattr(build, "HERE", tmp_path)
    before = build._asset_version()
    (static / "style.css").write_text((static / "style.css").read_text() + "\n/* changed */\n")
    assert build._asset_version() != before


def test_codegen_reads_fenced_replies_and_skips_papers_our_data_cannot_test():
    from leptokurtic import codegen

    assert codegen.extract_code("Here you go:\n```py\nx = 1\n```\nDone.") == "x = 1\n"
    assert codegen.extract_code("```\nx = 1\n```") == "x = 1\n"
    assert codegen.extract_code("```python\nx = 1\ny = 2") == "x = 1\ny = 2\n"     # cut off before closing fence
    assert codegen.extract_code("x = 1") == "x = 1\n"
    assert codegen.NEEDS_OTHER_DATA.search("implied correlation and the dispersion premium")
    assert codegen.NEEDS_OTHER_DATA.search("Harvesting the volatility risk premium with options")
    assert not codegen.NEEDS_OTHER_DATA.search("Time-series momentum on the S&P 500")
    assert codegen.NOT_SPY.search("Factor Momentum in Commodity Futures Markets")
    assert codegen.NOT_SPY.search("Duration Rotation in U.S. Treasury Fixed-Income ETFs")
    assert not codegen.NOT_SPY.search("Performance of Time-series Momentum Strategy: US Evidence")


def test_codegen_refuses_proxies_and_retries_cut_off_replies(monkeypatch, tmp_path):
    from leptokurtic import codegen
    from leptokurtic.extract import llm

    monkeypatch.setattr(llm, "enabled", lambda: True)
    card = {"id": "x-paper", "paper": {"title": "X"}, "extraction": {}}
    replies = {
        "cannot": ("CANNOT_IMPLEMENT: needs a trained LightGBM model on 51 stocks", "end_turn"),
        "cut": ("```python\nclass A(\n", "max_tokens"),
        "proxy": ('```python\n"""A rule-based proxy for the model."""\nimport numpy as np\nx = 1\n```',
                  "end_turn"),
    }
    for key, (text, stop) in replies.items():
        monkeypatch.setattr(llm, "call_with_stop", lambda prompt, max_tokens=0, t=text, s=stop: (t, s))
        out, res = codegen.generate(card, out_dir=tmp_path)
        assert out is None, key
        if key == "cannot":
            assert res.errors[0].startswith("not implementable faithfully")
        if key == "cut":
            assert res.errors == [codegen.TRUNCATED]
        if key == "proxy":
            assert any("proxy" in e for e in res.errors)
    assert codegen.NEEDS_MODEL.search("Regime-Aware LightGBM for Stock Market Forecasting")
    assert not codegen.NEEDS_MODEL.search("Performance of Time-series Momentum Strategy: US Evidence")


def test_generated_code_is_off_by_default(monkeypatch, tmp_path):
    """Audit F1: without the explicit sandbox flag, nothing AI-written is generated or executed."""
    from leptokurtic import runner

    monkeypatch.delenv("LEPTO_ALLOW_UNSANDBOXED_CODEGEN", raising=False)
    gen = tmp_path / "generated"
    gen.mkdir()
    (gen / "some_card.py").write_text("raise SystemExit('must not run')\n")
    monkeypatch.setattr(runner, "GENERATED", gen)
    assert runner.implemented({"some-card", "some_card"}) == {}
