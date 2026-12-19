"""Market-data providers for the replication stage.

Open data today, first-rate data tomorrow: every provider implements the same small
interface, so switching from Yahoo to OpenBB / Polygon / Databento / Norgate is a config
change (LEPTO_DATA_PROVIDER), not a code change.

Bars are returned as a pandas DataFrame indexed by date with columns
open, high, low, close, volume, and (where the vendor supplies it) adj_close.
Survivorship: free sources only list live tickers. Results built on them are labelled
`survivorship_risk=True` on the card until a point-in-time provider is configured.
"""

from __future__ import annotations

import os
from datetime import date
from typing import Protocol


class DataProvider(Protocol):
    name: str
    point_in_time: bool          # True only if delisted symbols and historical constituents are available

    def daily_bars(self, symbol: str, start: date, end: date): ...


class YahooProvider:
    """Free, adjusted daily bars via yfinance. Survivorship-biased; fine for ETFs and index futures proxies."""

    name = "yahoo"
    point_in_time = False

    def daily_bars(self, symbol: str, start: date, end: date):
        import yfinance as yf  # optional dependency: pip install theleptokurtic[data]

        df = yf.download(symbol, start=start.isoformat(), end=end.isoformat(), auto_adjust=False,
                         progress=False)
        if df.empty:
            raise LookupError(f"no data for {symbol}")
        if hasattr(df.columns, "levels"):           # yfinance may return a MultiIndex
            df.columns = df.columns.get_level_values(0)
        df = df.rename(columns=str.lower).rename(columns={"adj close": "adj_close"})
        return df[["open", "high", "low", "close", "adj_close", "volume"]]


class OpenBBProvider:
    """Any data source you have connected in OpenBB (https://openbb.co), on your own computer.

    Pick the OpenBB source with LEPTO_OPENBB_PROVIDER (default "yfinance"; others include
    "fmp", "polygon", "tiingo", "intrinio", "tradier", "cboe"). API keys live in OpenBB's own
    settings (~/.openbb_platform/user_settings.json), never in this repo or in GitHub.

    Licensing: most vendors allow private research and published *results*, not republishing
    raw prices. So bars from here feed local replications only; the site shows the statistics.
    """

    name = "openbb"
    point_in_time = False        # depends on the source; treated as survivorship-biased until proven otherwise

    def __init__(self, source: str | None = None):
        self.source = (source or os.getenv("LEPTO_OPENBB_PROVIDER", "yfinance")).lower()
        self.credit = f"OpenBB ({self.source})"

    def daily_bars(self, symbol: str, start: date, end: date):
        try:
            from openbb import obb
        except ImportError as e:  # pragma: no cover - depends on the user's machine
            raise RuntimeError("OpenBB is not installed: pip install openbb openbb-equity openbb-yfinance") from e
        if not hasattr(obb, "equity"):  # OpenBB 5 ships equity data as a separate extension
            raise RuntimeError("OpenBB equity extension missing: pip install openbb-equity openbb-yfinance "
                               f"(plus openbb-{self.source} for that source)")
        res = obb.equity.price.historical(symbol, start_date=start.isoformat(), end_date=end.isoformat(),
                                          interval="1d", provider=self.source)
        return normalise_bars(res.to_df(), symbol, self.source)


def normalise_bars(df, symbol: str, source: str = ""):
    """Vendor frame -> open, high, low, close, adj_close, volume indexed by date, oldest first."""
    import pandas as pd

    if df is None or len(df) == 0:
        raise LookupError(f"no data for {symbol} from {source or 'provider'}")
    df = df.copy()
    df.columns = [str(c).lower().replace(" ", "_") for c in df.columns]
    if "date" in df.columns:
        df = df.set_index("date")
    idx = pd.to_datetime(df.index)
    df.index = idx.tz_localize(None) if idx.tz is not None else idx
    df = df.rename(columns={"adjusted_close": "adj_close", "adj_close_price": "adj_close"})
    missing = [c for c in ("open", "high", "low", "close") if c not in df.columns]
    if missing:
        raise ValueError(f"{source}: bars for {symbol} lack columns {missing}")
    if "adj_close" not in df.columns:           # source returned already-adjusted or unadjusted prices only
        df["adj_close"] = df["close"]
    if "volume" not in df.columns:
        df["volume"] = float("nan")
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df[["open", "high", "low", "close", "adj_close", "volume"]].astype(float)


class _Premium:
    point_in_time = True
    env_key = ""

    def daily_bars(self, symbol: str, start: date, end: date):
        if not os.getenv(self.env_key):
            raise RuntimeError(f"{self.name}: set {self.env_key} to enable this provider")
        raise NotImplementedError(f"{self.name} adapter lands with the first-rate data upgrade")


class PolygonProvider(_Premium):
    name, env_key = "polygon", "POLYGON_API_KEY"


class DatabentoProvider(_Premium):
    name, env_key = "databento", "DATABENTO_API_KEY"


class NorgateProvider(_Premium):
    """Norgate Data: point-in-time US equities incl. delisted, and continuous futures."""

    name, env_key = "norgate", "NORGATE_DATA_PATH"


PROVIDERS = {p.name: p for p in (YahooProvider, OpenBBProvider, PolygonProvider, DatabentoProvider, NorgateProvider)}


def get_provider(name: str | None = None) -> DataProvider:
    name = (name or os.getenv("LEPTO_DATA_PROVIDER", "yahoo")).lower()
    if name not in PROVIDERS:
        raise KeyError(f"unknown provider {name!r}; choose from {sorted(PROVIDERS)}")
    return PROVIDERS[name]()
