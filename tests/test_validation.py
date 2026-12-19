"""Validation harness, orthogonality and verdict display."""

import json

import numpy as np
import pandas as pd
import pytest

from leptokurtic.extract.heuristic import extract_factor_model
from leptokurtic.factors import factor_regression
from leptokurtic.strategy_base import BaseSignalGenerator
from leptokurtic.validation import (
    auto_grid,
    block_bootstrap,
    deflated_sharpe,
    lookahead_check,
    pbo_cscv,
    temporal_split,
    validate,
)


def bars(r, start="2005-01-03"):
    idx = pd.bdate_range(start, periods=len(r))
    c = 100 * np.exp(np.cumsum(r))
    return pd.DataFrame({"open": c, "high": c * 1.005, "low": c * 0.995, "close": c, "volume": 5e7}, index=idx)


class Trend(BaseSignalGenerator):
    name = "trend"
    params = {"lookback": 60}

    def calculate_indicators(self, df):
        df["m"] = df["close"] / df["close"].shift(self.params["lookback"]) - 1
        return df

    def generate_entry_signals(self, df):
        return (df["m"] > 0).astype(int)

    def generate_exit_signals(self, df):
        return df["m"] < 0


class Cheat(BaseSignalGenerator):
    """Peeks one bar ahead: the classic hidden look-ahead bug."""
    name = "cheat"
    params = {"k": 1}

    def calculate_indicators(self, df):
        df["f"] = df["close"].shift(-self.params["k"]) / df["close"] - 1
        return df

    def generate_entry_signals(self, df):
        return (df["f"] > 0).astype(int)

    def generate_exit_signals(self, df):
        return df["f"] < 0


@pytest.fixture(scope="module")
def noise():
    return bars(np.random.default_rng(1).normal(0.0002, 0.011, 3000))


@pytest.fixture(scope="module")
def edge():
    rng = np.random.default_rng(1)
    drift = np.repeat(rng.choice([-1, 1], 3000 // 120 + 1), 120)[:3000] * 0.0012
    return bars(rng.normal(drift, 0.009))


def test_one_bar_lookahead_is_caught_and_rejected(noise):
    assert lookahead_check(Cheat(), noise)
    rep = validate(Cheat, noise, n_sims=100)
    assert rep.result.verdict == "REJECT" and rep.result.look_ahead_detected


def test_honest_strategy_is_not_flagged(noise):
    assert lookahead_check(Trend(), noise) == []


def test_noise_is_never_approved(noise):
    rep = validate(Trend, noise, n_sims=200)
    assert rep.result.verdict != "APPROVE"
    assert rep.bootstrap["p_value"] > 0.05


def test_planted_edge_is_detected(edge):
    rep = validate(Trend, edge, n_sims=300)
    assert rep.bootstrap["p_value"] < 0.05 and rep.bootstrap["ci_low"] > 0
    assert rep.walk_forward["wfe"] > 0.5


def test_split_is_strictly_ordered(noise):
    s = temporal_split(noise.index)
    assert len(s.train) == 1800 and s.train[-1] < s.validation[0] < s.test[0]


def test_pbo_high_for_pure_noise_low_for_a_dominant_variant():
    # Noise: the best in-sample variant is a coin flip out of sample, so PBO averages about 0.5
    # (a single dataset is noisy because its 12,870 splits are highly correlated).
    vals = [pbo_cscv(pd.DataFrame(np.random.default_rng(s).normal(0, 0.01, (1600, 20))))["pbo"] for s in range(12)]
    assert 0.35 < float(np.mean(vals)) < 0.65
    R = pd.DataFrame(np.random.default_rng(3).normal(0, 0.01, (1600, 20)))
    R[0] = R[0] + 0.003                                        # one genuinely better variant
    assert pbo_cscv(R)["pbo"] < 0.1


def test_deflated_sharpe_falls_with_more_trials(edge):
    r = edge["close"].pct_change().dropna()
    assert deflated_sharpe(r, 1)["dsr"] >= deflated_sharpe(r, 1000)["dsr"]


def test_bootstrap_is_reproducible(noise):
    r = noise["close"].pct_change().dropna()
    assert block_bootstrap(r, n_sims=50)["ci_low"] == block_bootstrap(r, n_sims=50)["ci_low"]


def test_auto_grid_keeps_base_point():
    g = auto_grid({"lookback": 252, "ma": 200, "z": 2.0})
    assert {"lookback": 252, "ma": 200, "z": 2.0} in g and len(g) <= 27


def test_factor_regression_recovers_exposures():
    rng = np.random.default_rng(0)
    idx = pd.bdate_range("2012-01-02", periods=2500)
    fac = pd.DataFrame({"Mkt-RF": rng.normal(3e-4, 0.01, 2500), "Mom": rng.normal(1e-4, 0.007, 2500),
                        "SMB": rng.normal(0, 0.005, 2500), "RF": 1e-4}, index=idx)
    s = fac["RF"] + 0.8 * fac["Mkt-RF"] + 0.5 * fac["Mom"] + rng.normal(0, 0.004, 2500)
    res = factor_regression(s, fac)
    assert abs(res["betas"]["Mkt-RF"] - 0.8) < 0.05 and abs(res["betas"]["Mom"] - 0.5) < 0.05
    assert res["r2"] > 0.6 and "Mostly known factors" in res["reading"]


@pytest.mark.parametrize("text,label", [
    ("Carhart four-factor alphas of 0.4% per month", "Carhart 4"),
    ("alphas relative to the Fama-French five-factor model", "Fama-French 5"),
    ("the CAPM alpha is 3%", "CAPM"),
    ("after controlling for known risk factors the premium survives", "factor-adjusted"),
    ("a Sharpe ratio of 1.2", None),
])
def test_factor_model_extraction(text, label):
    assert extract_factor_model(text).value == label


def test_notebook_has_verdict_and_orthogonality_sections():
    import glob

    from leptokurtic.notebooks import build_notebook
    d = json.load(open(sorted(glob.glob("catalog/cards/*.json"))[0], encoding="utf-8"))
    nb, _ = build_notebook(d, "paper")
    src = "\n".join("".join(c["source"]) if isinstance(c["source"], list) else c["source"] for c in nb["cells"])
    assert "Institutional verdict" in src and "factor_regression" in src and "scrambling" in src


def test_paper_page_shows_verdict_panel(tmp_path):
    import shutil

    from leptokurtic.catalog import Catalog
    from leptokurtic.site.build import build
    shutil.copytree("catalog", tmp_path / "cat", ignore=shutil.ignore_patterns("glossary"))
    shutil.copytree("catalog/glossary", tmp_path / "cat" / "glossary")
    cat = Catalog(tmp_path / "cat")
    card = cat.cards[0]
    card.replication = {"status": "replicated", "verdict": "CONDITIONAL", "verdict_reasons": ["not met: WFE > 0.5"],
                        "harness_version": "1.0", "universe": "SPY", "period_start": "2005-01-03",
                        "period_end": "2026-12-01", "run_date": "2026-12-18", "implementation": "test impl",
                        "strategy_file": "strategies/generated/x.py", "oos_sharpe": 0.4, "max_drawdown": -0.2,
                        "walk_forward_efficiency": 0.4, "mc_p_value": 0.03, "pbo": 0.3, "deflated_sharpe": 0.7,
                        "walk_forward": {"windows": 100, "win_rate": 0.55},
                        "bootstrap": {"ci_low": 0.1, "ci_high": 0.9},
                        "permutation": {"p_value": 0.04}, "red_flags": ["short history"],
                        "orthogonality": {"r2": 0.2, "alpha_ann": 0.03, "alpha_t": 2.1,
                                          "reading": "Largely orthogonal."}}
    cat.save_card(card)
    build(catalog_dir=str(tmp_path / "cat"), out_dir=str(tmp_path / "site"))
    html = (tmp_path / "site" / "paper" / f"{card.id}.html").read_text(encoding="utf-8")
    assert "verdict-CONDITIONAL" in html and "Walk-forward efficiency" in html and "Largely orthogonal" in html
