"""Gap Pattern (Type A) with a price-channel trend filter and a time exit.

Rules (public-domain pattern; specification as tested by Oxford Capital Strategies,
https://oxfordstrat.com/trading-strategies/gap-pattern/, after Dahlquist & Bauer (2012),
Technical Analysis of Gaps):
  Setup  long : Low[t]  > High[t-1]      (up gap)
         short: High[t] < Low[t-1]       (down gap)
  Filter trend is "long" once High[t] > highest high of the previous `filter_look_back` bars,
         "short" once Low[t] < lowest low of the previous `filter_look_back` bars; the state
         persists until the opposite breakout. Only trades in the trend direction are taken.
  Exit   time exit after `time_index` bars (handled by positions(max_hold=...)), or a close back
         through the gap (pattern exit).

Simplifications vs. the source (documented so the harness can judge them):
  * Entries execute at the next bar (close-to-close returns), not at the next open.
  * The pattern exit uses the close, not an intraday stop one tick beyond the gap.
  * The 6x ATR(20) catastrophe stop is omitted here.            # ASSUMED simplification
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from leptokurtic.strategy_base import BaseSignalGenerator


class GapPatternTrendFilter(BaseSignalGenerator):
    name = "Gap Pattern (Type A) with trend filter"
    source_card = "oxfordstrat-gap-pattern"
    params = {"filter_look_back": 50, "time_index": 25}   # source grid: [2..100] x [1..50]; mid-grid defaults ASSUMED

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        n = int(self.params["filter_look_back"])
        upper = df["high"].rolling(n).max().shift(1)       # previous n bars only
        lower = df["low"].rolling(n).min().shift(1)
        breakout = np.where(df["high"] > upper, 1, np.where(df["low"] < lower, -1, np.nan))
        df["trend"] = pd.Series(breakout, index=df.index).ffill().fillna(0)
        df["gap_up"] = df["low"] > df["high"].shift(1)
        df["gap_down"] = df["high"] < df["low"].shift(1)
        df["gap_level_long"] = df["high"].shift(1).where(df["gap_up"]).ffill()
        df["gap_level_short"] = df["low"].shift(1).where(df["gap_down"]).ffill()
        return df

    def generate_entry_signals(self, df: pd.DataFrame) -> pd.Series:
        long_ = df["gap_up"] & (df["trend"] > 0)
        short = df["gap_down"] & (df["trend"] < 0)
        return pd.Series(np.where(long_, 1, np.where(short, -1, 0)), index=df.index)

    def generate_exit_signals(self, df: pd.DataFrame) -> pd.Series:
        # close back through the most recent gap in either direction
        return (df["close"] < df["gap_level_long"]) | (df["close"] > df["gap_level_short"])

    def positions(self, df: pd.DataFrame, max_hold: int | None = None) -> pd.Series:
        return super().positions(df, max_hold=max_hold or int(self.params["time_index"]))
