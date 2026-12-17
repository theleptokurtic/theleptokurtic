import importlib.util
from pathlib import Path

import pytest

from leptokurtic.codegen import static_check
from leptokurtic.replicate import ReplicationResult, decide

GOOD = '''
import pandas as pd
from leptokurtic.strategy_base import BaseSignalGenerator
class S(BaseSignalGenerator):
    def calculate_indicators(self, df):
        df["ma"] = df["close"].rolling(20).mean()
        return df
    def generate_entry_signals(self, df):
        return (df["close"] > df["ma"]).astype(int)
    def generate_exit_signals(self, df):
        return df["close"] < df["ma"]
'''


def test_clean_strategy_passes():
    assert static_check(GOOD).ok


@pytest.mark.parametrize("bad,msg", [
    ('df["close"].shift(-1)', "future"),
    ('df["close"].rolling(5, center=True).mean()', "center"),
    ("import os", "not allowed"),
    ('open("x")', "not allowed"),
])
def test_look_ahead_and_sandbox_violations_fail(bad, msg):
    code = GOOD.replace('return df\n', f'x = {bad}\n        return df\n') if "import" not in bad else bad + "\n" + GOOD
    res = static_check(code)
    assert not res.ok and any(msg in e for e in res.errors)


def test_full_sample_statistic_is_warned():
    res = static_check(GOOD.replace('df["close"].rolling(20).mean()', 'df["close"] - df["close"].mean()'))
    assert res.ok and any("whole sample" in w for w in res.warnings)


def test_example_strategy_passes_and_has_no_look_ahead():
    pd = pytest.importorskip("pandas")
    np = pytest.importorskip("numpy")
    path = Path(__file__).parents[1] / "strategies/examples/gap_pattern_trend_filter.py"
    assert static_check(path.read_text()).ok
    spec = importlib.util.spec_from_file_location("gap", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rng = np.random.default_rng(1)
    n = 800
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.012, n)))
    o = c * np.exp(rng.normal(0, 0.006, n))
    df = pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.004, "low": np.minimum(o, c) * 0.996,
                       "close": c, "volume": 1.0}, index=pd.bdate_range("2015-01-01", periods=n))
    s = mod.GapPatternTrendFilter()
    full, cut = s.positions(df), s.positions(df.iloc[:500])
    assert (full.iloc[:500] == cut).all()                      # truncating the future changes nothing
    assert full.iloc[0] == 0                                   # one-bar execution lag


def test_verdict_rules():
    ok = ReplicationResult(oos_sharpe=0.9, max_drawdown=-0.18, walk_forward_efficiency=0.7, mc_p_value=0.01)
    assert decide(ok)[0] == "APPROVE"
    assert decide(ok.model_copy(update={"mc_p_value": 0.2}))[0] == "REJECT"
    assert decide(ok.model_copy(update={"walk_forward_efficiency": 0.4}))[0] == "CONDITIONAL"
    assert decide(ok.model_copy(update={"look_ahead_detected": True}))[0] == "REJECT"
    assert decide(ReplicationResult())[0] == "CONDITIONAL"     # missing metrics never approve
