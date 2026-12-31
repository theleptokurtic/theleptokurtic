"""Strategy interface shared by generated code, examples and the validation harness.

Mirrors the BaseSignalGenerator pattern of the project's backtesting framework:
calculate_indicators -> generate_entry_signals -> generate_exit_signals, followed by
`positions()`, which turns signals into a position series that is SHIFTED BY ONE BAR so a
signal computed on bar t's close can only be traded from bar t+1. Strategies never shift
for execution themselves; the base class does it exactly once.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd

REQUIRED_COLUMNS = ("open", "high", "low", "close")


class BaseSignalGenerator(ABC):
    """Subclass and implement the three hooks. Inputs: one instrument's daily OHLCV DataFrame."""

    name: str = "unnamed"
    source_card: str | None = None        # catalog card id or review id this implements
    params: dict = {}

    def __init__(self, **params):
        self.params = {**type(self).params, **params}

    # --- hooks -------------------------------------------------------------------------
    @abstractmethod
    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add indicator columns using only information available at each bar's close."""

    @abstractmethod
    def generate_entry_signals(self, df: pd.DataFrame) -> pd.Series:
        """+1 = enter long, -1 = enter short, 0 = no entry; indexed like df."""

    @abstractmethod
    def generate_exit_signals(self, df: pd.DataFrame) -> pd.Series:
        """True on bars where an open position should be closed (evaluated at the close)."""

    # --- engine-facing -----------------------------------------------------------------
    def positions(self, df: pd.DataFrame, max_hold: int | None = None) -> pd.Series:
        """State machine over entries/exits, then shift(1) for next-bar execution."""
        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"missing columns: {missing}")
        d = self.calculate_indicators(df.copy())
        entry = self.generate_entry_signals(d).reindex(d.index).fillna(0).astype(int)
        exit_ = self.generate_exit_signals(d).reindex(d.index).fillna(False).astype(bool)
        pos = pd.Series(0, index=d.index, dtype=int)
        cur, held = 0, 0
        for i in range(len(d.index)):
            if cur != 0:
                held += 1
                if exit_.iat[i] or (max_hold is not None and held >= max_hold):
                    cur, held = 0, 0
            sig = int(entry.iat[i])
            if sig != 0 and (cur == 0 or (sig > 0) != (cur > 0)):
                cur, held = sig, 0          # open when flat, or reverse on an opposite entry (audit F6)
            pos.iat[i] = cur
        return pos.shift(1).fillna(0).astype(int)     # the one and only execution lag

    def returns(self, df: pd.DataFrame, cost_per_trade: float = 0.0, **kw) -> pd.Series:
        """Close-to-close strategy returns net of a simple per-trade cost (fraction of notional)."""
        pos = self.positions(df, **kw)
        r = df["close"].pct_change(fill_method=None).fillna(0)
        trades = pos.diff().abs().fillna(pos.abs())
        return pos * r - trades * cost_per_trade
