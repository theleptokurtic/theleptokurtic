"""Every notebook template must run top to bottom (yfinance replaced by synthetic prices)."""
import sys
import types

import pytest

pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")
pytest.importorskip("matplotlib")

from leptokurtic.notebooks import TEMPLATES, build_notebook  # noqa: E402


def _fake_download(ticker, start=None, end=None, auto_adjust=True, progress=False):
    rng = np.random.default_rng(abs(hash(ticker)) % 2**32)
    n = 1500
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, n)))
    o = c * np.exp(rng.normal(0, 0.005, n))
    cols = pd.MultiIndex.from_product([["Open", "High", "Low", "Close", "Volume"], [ticker]])
    return pd.DataFrame(np.c_[o, np.maximum(o, c) * 1.004, np.minimum(o, c) * 0.996, c, np.full(n, 1e6)],
                        index=pd.bdate_range("2015-01-02", periods=n), columns=cols)


def _entry(families):
    ev = {"value": None, "snippet": None, "method": "heuristic"}
    x = {k: dict(ev) for k in ("sample_years", "sharpe", "t_stat", "out_of_sample", "transaction_costs",
                               "code_url", "sample_start", "sample_end")}
    x.update(families=families, summary=None)
    return {"id": "t", "paper": {"title": "T", "url": "https://example.org"}, "extraction": x,
            "score": {"grade": "E", "total": 0, "coverage": 0}, "triage": {"asset_classes": ["equities"]}}


@pytest.mark.parametrize("families,template", [
    (["momentum"], "trend"), (["mean_reversion"], "mean_reversion"), (["technical_indicators"], "macd"),
    (["seasonality_calendar"], "seasonality"), (["volatility"], "volatility"), (["stat_arb_pairs"], "pairs"),
])
def test_notebook_runs(monkeypatch, families, template):
    import matplotlib
    matplotlib.use("Agg")
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=_fake_download))
    nb, _ = build_notebook(_entry(families), "paper")
    assert nb["metadata"]["theleptokurtic"]["template"] == template and template in TEMPLATES
    g = {"display": lambda *_: None}
    for cell in nb["cells"]:
        src = "".join(cell["source"])
        if cell["cell_type"] == "code" and "%pip" not in src:
            exec(compile(src, "nb", "exec"), g)          # includes the look-ahead assertion
    assert "summary" in g and g["summary"].shape[1] == 2
