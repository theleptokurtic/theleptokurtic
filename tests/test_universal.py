"""The universal backtest template and the two strategy types."""
import numpy as np
import pandas as pd
import pytest

from leptokurtic.codegen import static_check
from leptokurtic.taxonomy import FAMILIES, STRATEGY_TYPES, strategy_types
from leptokurtic.universal import build_universal
from leptokurtic.universal_rules import RULES, market_character


def bars(phi=0.0, seed=1, n=2600):
    g = np.random.default_rng(seed)
    e, r = g.standard_t(5, n) * 0.008, np.zeros(n)
    for i in range(1, n):
        r[i] = 0.0003 + phi * r[i - 1] + e[i]
    c = 100 * np.exp(np.cumsum(r))
    o = c * np.exp(g.normal(0, 0.002, n))
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.002, "low": np.minimum(o, c) * 0.998, "close": c,
                         "volume": 7e7}, index=pd.bdate_range("2014-01-02", periods=n, name="date"))


def test_types_use_real_families_and_do_not_overlap():
    fams = [f for t in STRATEGY_TYPES.values() for f in t["families"]]
    assert set(fams) <= set(FAMILIES) and len(fams) == len(set(fams))
    assert strategy_types(["momentum", "mean_reversion"]) == ["mr", "ar"] and strategy_types(["volatility"]) == []


def test_market_character_finds_the_sign_it_was_given():
    assert market_character(bars(-0.2)).loc[2, "reading"] == "moves snap back"
    assert market_character(bars(0.2)).loc[2, "reading"] == "moves continue"
    false_alarms = [(market_character(bars(0, s))["p adjusted"] < 0.05).any() for s in range(60)]
    assert np.mean(false_alarms) <= 0.12


@pytest.mark.parametrize("name", list(RULES))
def test_example_rules_are_safe_and_see_no_future(name):
    from leptokurtic.validation import lookahead_check

    df = bars()
    assert lookahead_check(RULES[name](), df) == []
    pos = RULES[name]().positions(df)
    assert set(pos.unique()) == {0, 1}


def test_example_rules_pass_the_static_checker():
    import ast
    import inspect

    from leptokurtic import universal_rules

    src = inspect.getsource(universal_rules)
    for node in ast.parse(src).body:
        if isinstance(node, ast.ClassDef):
            code = ("import pandas as pd\nfrom leptokurtic.strategy_base import BaseSignalGenerator\n\n\n"
                    + ast.get_source_segment(src, node) + "\n")
            assert static_check(code).ok, (node.name, static_check(code).errors)


@pytest.mark.parametrize("strategy", list(RULES))
def test_notebook_runs_top_to_bottom_for_both_markets(strategy, monkeypatch, capsys):
    pytest.importorskip("matplotlib").use("Agg")
    import matplotlib.pyplot as plt

    from leptokurtic import runner, validation

    asked = []
    monkeypatch.setattr(runner, "adjusted_bars", lambda prov, ticker: asked.append(ticker) or bars(seed=len(asked)))
    real = validation.validate
    monkeypatch.setattr(validation, "validate", lambda *a, **k: real(*a, **{**k, "n_sims": 50}))
    monkeypatch.setattr(plt, "show", lambda: None)
    shown = []
    ns = {"display": shown.append, "__name__": "__main__"}
    for cell in build_universal("theleptokurtic/theleptokurtic")["cells"]:
        src = "".join(cell["source"])
        if cell["cell_type"] == "code" and "%pip" not in src:
            exec(compile(src.replace('STRATEGY = "mean reversion"', f'STRATEGY = "{strategy}"')
                         .replace("VERSIONS_TRIED = 1 ", "VERSIONS_TRIED = 20 "), "cell", "exec"), ns)
    plt.close("all")
    out = capsys.readouterr().out
    assert asked == ["SPY", "QQQ"] and out.count("data looks fine") == 2 and "64%" in out
    assert list(shown[-1].columns) == ["S&P 500", "Nasdaq-100"] and shown[-1].loc["Verdict"].notna().all()


def test_notebook_stays_educational():
    text = "".join("".join(c["source"]) for c in build_universal("a/b")["cells"])
    assert "not investment advice" in text and "CHANGE ME" in text and "leptokurtic.com/methodology" in text


def test_missing_prices_are_removed_and_reported_not_filled():
    from leptokurtic.runner import adjusted_bars

    class Prov:
        def __init__(self, holes):
            self.holes = holes

        def daily_bars(self, *a):
            df = bars().assign(adj_close=lambda d: d["close"])
            df.iloc[self.holes, :5] = np.nan
            df.iloc[self.holes, df.columns.get_loc("adj_close")] = np.nan
            return df

    out = adjusted_bars(Prov([700, -1]))
    assert len(out) == len(bars()) - 2 and len(out.attrs["dropped"]) == 2 and not out[["close"]].isna().any().any()
    assert out.loc["2015":].attrs["dropped"] == out.attrs["dropped"]
    with pytest.raises(ValueError, match="broken"):
        adjusted_bars(Prov(list(range(100, 140))))
