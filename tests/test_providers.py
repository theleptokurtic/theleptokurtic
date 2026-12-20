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
