"""Market-data providers for the replication stage.

Open data today, first-rate data tomorrow: every provider implements the same small
interface, so switching from Yahoo to Polygon / Databento / Norgate / CRSP is a config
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


PROVIDERS = {p.name: p for p in (YahooProvider, PolygonProvider, DatabentoProvider, NorgateProvider)}


def get_provider(name: str | None = None) -> DataProvider:
    name = (name or os.getenv("LEPTO_DATA_PROVIDER", "yahoo")).lower()
    if name not in PROVIDERS:
        raise KeyError(f"unknown provider {name!r}; choose from {sorted(PROVIDERS)}")
    return PROVIDERS[name]()
