import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def test_importer_splits_terms_labels_and_split_bold_runs():
    pytest.importorskip("bs4")
    import import_glossary as ig

    html = """<p><strong>Alpha:</strong> excess return. See <strong>Beta</strong>.</p>
<p><strong>Drivers:</strong> an inner label, not a term.</p>
<p><strong>Bad oversold</strong> <strong>condition:</strong> a split bold run.</p>
<p><strong>Idiosyncratic risk: (</strong>also known as specific risk) unique to one asset.</p>
<p><strong>Beta:</strong> sensitivity to the market <span class="math display">$$\\beta$$</span></p>
<p>References:</p><p>Fama (1970).</p>"""
    order = ["alpha", "bad oversold condition", "idiosyncratic risk", "beta"]
    entries, refs = ig.parse(html, Path("/nonexistent"), order)
    names = [e["term"] for e in entries]
    assert names == ["Alpha", "Bad oversold condition", "Beta", "Idiosyncratic risk"]      # A-Z order
    alpha = entries[0]
    assert "inner label" in alpha["text"]                                   # label stays inside the definition
    assert 'class="xref"' in alpha["html"] and alpha["see"] == ["beta"]     # "See Beta" became a link
    assert entries[3]["text"].startswith("(also known as")
    assert "math" in entries[2]["html"] and "Fama" in refs


def test_symbol_font_and_letters():
    pytest.importorskip("bs4")
    import import_glossary as ig

    assert ig.fix_symbols("\uf062 and \uf073") == "β and σ"
    assert ig.letter_of("(Arithmetical) Average rate of return") == "A"
    assert ig.letter_of("12-Minus-1 Rule") == "0-9"
    assert ig.sort_key('"Smart" beta') == "smart\" beta"


def test_categories_prefer_author_draft():
    from leptokurtic.site.glossary_categories import classify

    draft = {"momentum": "factor"}
    assert classify("Momentum", "", draft) == "factor"
    assert classify("Maximum drawdown", "", {}) == "risk"
    assert classify("Anaconda navigator", "a distribution of python", {}) == "tech"
    assert classify("Augmented Dickey-Fuller (ADF) Test", "", {}) == "stats"


def test_site_builds_glossary(tmp_path):
    from leptokurtic.site.build import build

    build(catalog_dir=str(ROOT / "catalog"), out_dir=str(tmp_path / "site"))
    g = tmp_path / "site" / "glossary"
    terms = json.loads((g / "terms.json").read_text())
    assert len(terms) > 1500 and {"t", "s", "f", "p", "c"} <= set(terms[0])
    sharpe = next(t for t in terms if t["t"] == "Sharpe ratio")
    page = (g / sharpe["f"]).read_text()
    assert f'id="{sharpe["s"]}"' in page and "data-pagefind-body" in page
    assert (g / "topic-risk.html").exists() and (g / "index.html").exists()
    assert (tmp_path / "site" / "static" / "katex" / "katex.min.js").exists()


def test_fulltext_upgrades_a_card(tmp_path):
    import shutil

    from leptokurtic.catalog import Catalog
    from leptokurtic.fulltext import add_fulltext

    shutil.copytree(ROOT / "catalog", tmp_path / "cat")
    cat = Catalog(tmp_path / "cat")
    cid = "statistical-arbitrage-for-multiple-co-integrated-stocks"
    text = ("We test S&P 500 constituents from 2000 through 2021. " + "x " * 1500 +
            "Out-of-sample, the Sharpe ratio is 1.12 with a t-statistic of 3.4 after transaction costs. "
            "\nReferences\n A Sharpe ratio of 9.9 in Smith (1999).")
    r = add_fulltext(cat, cid, None, text=text)
    card = next(c for c in Catalog(tmp_path / "cat").cards if c.id == cid)
    assert card.extraction.text_basis == "full_text" and card.extraction.sharpe.value == 1.12
    assert "abstract_only" not in card.score.flags and r["score"] > 22
    # references ignored, and the full text itself is never stored on the card
    assert card.fulltext and "9.9" not in json.dumps(card.model_dump(mode="json"))
