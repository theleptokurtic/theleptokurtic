"""Example rules for the universal backtest template: one mean-reversion, one autoregression, one blank.

These are textbook examples that show how the template works. They are not recommendations, and the harness is
expected to reject them often. The notebook shows this file's source so that readers can edit it.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from leptokurtic.strategy_base import BaseSignalGenerator


class MeanReversion(BaseSignalGenerator):
    """Prices snap back. Buy when the close falls k standard deviations below its average, sell at the average."""

    name = "Mean reversion (Bollinger band)"
    params = {"days": 20, "k": 2.0}

    def calculate_indicators(self, df):
        avg = df["close"].rolling(self.params["days"]).mean()
        df["avg"] = avg
        df["low_band"] = avg - self.params["k"] * df["close"].rolling(self.params["days"]).std()
        return df

    def generate_entry_signals(self, df):
        return (df["close"] < df["low_band"]).astype(int)

    def generate_exit_signals(self, df):
        return df["close"] >= df["avg"]


class AutoRegression(BaseSignalGenerator):
    """The past predicts the next move. Fit  next return = a + b * last return  on past data only, then hold the
    market while the forecast is above zero. b > 0 means moves tend to continue, b < 0 means they tend to reverse."""

    name = "Autoregression (AR model)"
    params = {"horizon": 21, "window": 756}

    def calculate_indicators(self, df):
        w = self.params["window"]
        now = df["close"] / df["close"].shift(self.params["horizon"]) - 1     # the return over the last horizon
        before = now.shift(self.params["horizon"])                            # the return just before that
        df["b"] = now.rolling(w).cov(before) / before.rolling(w).var()
        df["a"] = now.rolling(w).mean() - df["b"] * before.rolling(w).mean()
        df["forecast"] = df["a"] + df["b"] * now
        return df

    def generate_entry_signals(self, df):
        return (df["forecast"] > 0).astype(int)

    def generate_exit_signals(self, df):
        return df["forecast"] <= 0


class MyRules(BaseSignalGenerator):
    """Your own rules go here. As a placeholder: hold the market while it is above its 200-day average."""

    name = "My rules"
    params = {"days": 200}

    def calculate_indicators(self, df):
        df["avg"] = df["close"].rolling(self.params["days"]).mean()     # CHANGE ME
        return df

    def generate_entry_signals(self, df):
        return (df["close"] > df["avg"]).astype(int)                    # CHANGE ME: 1 = buy, -1 = short, 0 = nothing

    def generate_exit_signals(self, df):
        return df["close"] < df["avg"]                                  # CHANGE ME: True = get out


RULES = {"mean reversion": MeanReversion, "autoregression": AutoRegression, "my rules": MyRules}


def market_character(df: pd.DataFrame, horizons: tuple[int, ...] = (2, 5, 21, 63)) -> pd.DataFrame:
    """Does this market tend to continue or to snap back? Variance ratio test of Lo and MacKinlay (1988).

    Ratio above 1: moves continue (positive autocorrelation). Below 1: they reverse. Uses the version that allows
    for changing volatility. `p` is adjusted for testing several horizons (Holm).
    """
    x = np.diff(np.log(df["close"].to_numpy(dtype=float)))
    n, mu = len(x), x.mean()
    d2 = (x - mu) ** 2
    var1 = d2.sum() / (n - 1)
    rows = []
    for q in horizons:
        if n < 10 * q:
            continue
        sums = np.convolve(x, np.ones(q), mode="valid")
        varq = ((sums - q * mu) ** 2).sum() / (q * (n - q + 1) * (1 - q / n))
        theta = sum((2 * (q - j) / q) ** 2 * (d2[j:] * d2[:-j]).sum() / d2.sum() ** 2 for j in range(1, q))
        ratio = varq / var1
        z = (ratio - 1) / math.sqrt(theta)
        rows.append({"days": q, "variance ratio": ratio, "z": z, "p": math.erfc(abs(z) / math.sqrt(2))})
    out = pd.DataFrame(rows).set_index("days")
    worst = 0.0
    for i, day in enumerate(out["p"].sort_values().index):              # Holm adjustment
        worst = max(worst, min(1.0, out.loc[day, "p"] * (len(out) - i)))
        out.loc[day, "p adjusted"] = worst
    out["reading"] = np.where(out["p adjusted"] >= 0.05, "cannot tell",
                              np.where(out["variance ratio"] > 1, "moves continue", "moves snap back"))
    return out
