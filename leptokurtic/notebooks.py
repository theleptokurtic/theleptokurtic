"""Starter Jupyter notebooks for every catalog entry (papers and practitioner reviews).

Each notebook is self-contained (no need to install this package) and teaches the honest
workflow end to end:
  1. what the source claims, and how credible our rubric thinks it is
  2. free data (Yahoo Finance via yfinance)
  3. a strategy written against the BaseSignalGenerator interface
  4. a backtest with transaction costs, an equity curve and key statistics
  5. a look-ahead truncation test and a simple out-of-sample split

When we have a verified implementation (strategies/examples/), the notebook uses it.
Otherwise it uses a clearly labelled STARTER template for the paper's strategy family, so a
beginner gets runnable code immediately and knows exactly which parts to replace.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO = os.environ.get("LEPTO_REPO") or os.environ.get("GITHUB_REPOSITORY") or "theleptokurtic/theleptokurtic"

# ----------------------------------------------------------------------------- shared cells

SETUP = """# Run this once (Colab already has pandas/numpy/matplotlib)
%pip install -q yfinance pandas numpy matplotlib"""

IMPORTS = '''import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import yfinance as yf
from abc import ABC, abstractmethod

def load_daily(ticker: str, start: str = "2000-01-01", end: str | None = None) -> pd.DataFrame:
    """Daily OHLCV from Yahoo Finance, split/dividend adjusted. Free data: fine for learning,
    but it only lists today's tickers (survivorship bias) and has occasional bad prints."""
    df = yf.download(ticker, start=start, end=end, auto_adjust=True, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
    assert not df.index.duplicated().any(), "duplicate dates"
    assert (df["high"] >= df["low"]).all(), "high < low: bad data"
    return df'''

BASE_CLASS = '''class BaseSignalGenerator(ABC):
    """Write indicators and signals using ONLY data up to each bar's close.
    positions() shifts by one bar, so a signal on day t is traded on day t+1."""
    params: dict = {}

    def __init__(self, **params):
        self.params = {**type(self).params, **params}

    @abstractmethod
    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame: ...
    @abstractmethod
    def generate_entry_signals(self, df: pd.DataFrame) -> pd.Series: ...   # +1 long, -1 short, 0 none
    @abstractmethod
    def generate_exit_signals(self, df: pd.DataFrame) -> pd.Series: ...    # True = close the position

    def positions(self, df: pd.DataFrame, max_hold: int | None = None) -> pd.Series:
        d = self.calculate_indicators(df.copy())
        entry = self.generate_entry_signals(d).reindex(d.index).fillna(0).astype(int)
        exit_ = self.generate_exit_signals(d).reindex(d.index).fillna(False).astype(bool)
        pos, cur, held = pd.Series(0, index=d.index, dtype=int), 0, 0
        for i in range(len(d)):
            if cur != 0:
                held += 1
                if exit_.iat[i] or (max_hold is not None and held >= max_hold):
                    cur, held = 0, 0
            if cur == 0 and entry.iat[i] != 0:
                cur, held = int(entry.iat[i]), 0
            pos.iat[i] = cur
        return pos.shift(1).fillna(0).astype(int)   # the only execution lag'''

BACKTEST = '''COST_BPS = 5          # cost per trade in basis points of notional (commission + spread + slippage)

def backtest(strategy, df, cost_bps=COST_BPS):
    pos = strategy.positions(df)
    ret = df["close"].pct_change().fillna(0)
    trades = pos.diff().abs().fillna(pos.abs())
    strat = pos * ret - trades * cost_bps / 1e4
    return strat, pos

def stats(r: pd.Series) -> pd.Series:
    r = r.dropna()
    years = len(r) / 252
    equity = (1 + r).cumprod()
    dd = equity / equity.cummax() - 1
    sharpe = np.sqrt(252) * r.mean() / r.std() if r.std() > 0 else np.nan
    return pd.Series({
        "CAGR": equity.iloc[-1] ** (1 / years) - 1 if years > 0 else np.nan,
        "Volatility": r.std() * np.sqrt(252),
        "Sharpe": sharpe,
        "t-stat (≈ Sharpe·√years)": sharpe * np.sqrt(years),
        "Max drawdown": dd.min(),
        "Years": years,
    })

strat_ret, pos = backtest(strategy, data)
buy_hold = data["close"].pct_change().fillna(0)
summary = pd.DataFrame({"Strategy": stats(strat_ret), "Buy & hold": stats(buy_hold)})
display(summary.style.format("{:.2f}"))
print(f"Trades: {int((pos.diff().abs() > 0).sum())}   Time in market: {(pos != 0).mean():.0%}")

ax = (1 + pd.DataFrame({"Strategy": strat_ret, "Buy & hold": buy_hold})).cumprod().plot(
    figsize=(10, 4), logy=True, title=f"{strategy.name}: growth of $1 (log scale, after {COST_BPS} bps costs)")
ax.set_ylabel("Growth of $1"); plt.show()'''

CHECKS = '''# 1) Look-ahead test. The position held on day k is decided at the close of day k-1, so scrambling
#    day k's prices must not change it (or anything earlier). A strategy that peeks at the future fails.
rng = np.random.default_rng(5)
full_pos = strategy.positions(data)
for k in rng.integers(len(data) // 5, len(data) - 1, size=10):
    d = data.iloc[:k + 1].copy()
    d.iloc[-1, [d.columns.get_loc(c) for c in ("open", "high", "low", "close")]] *= 1.37
    assert (strategy.positions(d).values == full_pos.iloc[:k + 1].values).all(), (
        f"LOOK-AHEAD BIAS: changing only the prices on {data.index[k].date()} changed an earlier or same-day position")
print("✓ No look-ahead: scrambling a future day never changes today's position")

# 2) A simple out-of-sample check: design on the first 70%, judge on the last 30%.
cut = int(len(data) * 0.7)
is_sharpe = stats(strat_ret.iloc[:cut])["Sharpe"]
oos_sharpe = stats(strat_ret.iloc[cut:])["Sharpe"]
print(f"In-sample Sharpe {is_sharpe:.2f} | Out-of-sample Sharpe {oos_sharpe:.2f} | "
      f"degradation ratio {oos_sharpe / is_sharpe if is_sharpe else float('nan'):.2f}")
print("Rule of thumb: out-of-sample Sharpe below half the in-sample Sharpe is a warning sign.")'''

VERDICT = '''# Institutional verdict: walk-forward, Monte Carlo, permutation test, PBO, Deflated Sharpe, White's Reality Check.
# Costs: 10 bps commission + 5 bps spread + square-root market impact + 2 bps random slippage (Prompt 8.1).
%pip install -q "theleptokurtic @ git+https://github.com/__REPO__"
from leptokurtic.validation import validate, CostModel

report = validate(type(strategy), data, params=strategy.params, costs=CostModel(), universe=TICKER)
print(report.text())
print("\\nLast walk-forward windows (parameters re-chosen on each 252-day training window):")
display(report.wf_table.tail(6)[["test_start", "test_end", "params", "is_sharpe", "oos_sharpe"]].round(2))

if report.bootstrap:
    ax = pd.Series(report.bootstrap["distribution"]).plot.hist(bins=40, figsize=(8, 3),
                                                               title="Monte Carlo: Sharpe ratios of 1,000 block-bootstrap resamples")
    ax.axvline(report.bootstrap["sharpe"], color="crimson", lw=2, label="actual")
    ax.axvline(0, color="grey", ls="--", label="no edge"); ax.legend(); plt.show()
print("APPROVE needs: OOS Sharpe > 0.5, max drawdown better than -25%, WFE > 0.5, Monte Carlo p < 0.05, no red flags.")'''

ORTHO = '''# Orthogonality: how much of this strategy is just known factor exposure?
# r_strategy - r_f = alpha + beta_mkt*MKT + beta_smb*SMB + beta_hml*HML + beta_rmw*RMW + beta_cma*CMA + beta_mom*MOM + e
from leptokurtic.factors import load_french_factors, etf_proxy_factors, factor_regression
try:
    factors, source = load_french_factors(), "Fama-French 5 factors + momentum (Kenneth French data library)"
except Exception as e:
    factors, source = etf_proxy_factors(load_daily), f"ETF proxies (French library unreachable: {type(e).__name__})"

res = factor_regression(strat_ret, factors)
if "error" in res:
    print(res["error"])
else:
    print(f"Factors: {source}  |  {res['start']} → {res['end']} ({res['n_days']} days)\\n")
    print(res["reading"], "\\n")
    display(pd.DataFrame({"beta": res["betas"], "t-stat (Newey-West)": res["beta_t"]}).round(2))
    print(f"R² {res['r2']:.2f} | alpha {res['alpha_ann']:.2%} a year (t = {res['alpha_t']:.2f}) | "
          f"information ratio {res['information_ratio']:.2f}")
    print("Low R² = orthogonal (new information). High R² = you could get most of this from cheap factor funds.")'''

NEXT_STEPS = """## Where to go next

1. **Replace the placeholders** with the exact rules from the source (they are marked `# STARTER` or `# ASSUMED`).
2. **Try other markets** by changing `TICKER`. A real edge should not live in one ticker only.
3. **Raise `COST_BPS`** until the strategy stops working: that is your margin of safety.
4. **Do not tune parameters on the whole history.** Every setting you try is another lottery ticket
   (see *multiple testing* in the [glossary](https://theleptokurtic.com/start.html#multiple_testing)).
5. Sections 6 and 7 run the institutional battery and the factor check; read the
   [methodology](https://theleptokurtic.com/methodology.html) for how each number is computed.

*Educational scientific research, not investment advice. Backtests are hypothetical and designed with hindsight.*"""

# ----------------------------------------------------------------------------- family templates

TEMPLATES: dict[str, tuple[str, str]] = {
    "trend": ("Time-series momentum / trend following", '''class StarterStrategy(BaseSignalGenerator):
    """STARTER template: long when the price is above its long moving average AND up over the
    lookback; flat otherwise. Replace with the paper's exact rules."""
    name = "Trend starter"
    params = {"lookback": 252, "ma": 200}              # STARTER defaults (12-month momentum, 200-day MA)

    def calculate_indicators(self, df):
        df["mom"] = df["close"] / df["close"].shift(self.params["lookback"]) - 1
        df["ma"] = df["close"].rolling(self.params["ma"]).mean()
        return df

    def generate_entry_signals(self, df):
        return ((df["mom"] > 0) & (df["close"] > df["ma"])).astype(int)

    def generate_exit_signals(self, df):
        return (df["mom"] < 0) | (df["close"] < df["ma"])'''),
    "mean_reversion": ("Short-term mean reversion", '''class StarterStrategy(BaseSignalGenerator):
    """STARTER template: buy when the close is unusually far below its recent average
    (z-score < -entry_z), exit when it returns to the average. Replace with the paper's rules."""
    name = "Mean-reversion starter"
    params = {"window": 20, "entry_z": 2.0}             # STARTER defaults

    def calculate_indicators(self, df):
        m = df["close"].rolling(self.params["window"]).mean()
        s = df["close"].rolling(self.params["window"]).std()
        df["z"] = (df["close"] - m) / s                 # rolling, so no future data leaks in
        return df

    def generate_entry_signals(self, df):
        return (df["z"] < -self.params["entry_z"]).astype(int)

    def generate_exit_signals(self, df):
        return df["z"] > 0'''),
    "macd": ("Technical indicator (MACD crossover)", '''class StarterStrategy(BaseSignalGenerator):
    """STARTER template: classic MACD(12, 26, 9) line/signal crossover, long only.
    Replace with the indicator and rules the source actually tests."""
    name = "MACD starter"
    params = {"fast": 12, "slow": 26, "signal": 9}      # the "traditional" parameters

    def calculate_indicators(self, df):
        macd = df["close"].ewm(span=self.params["fast"], adjust=False).mean() - \\
               df["close"].ewm(span=self.params["slow"], adjust=False).mean()
        df["macd"], df["signal"] = macd, macd.ewm(span=self.params["signal"], adjust=False).mean()
        return df

    def generate_entry_signals(self, df):
        cross_up = (df["macd"] > df["signal"]) & (df["macd"].shift(1) <= df["signal"].shift(1))
        return cross_up.astype(int)

    def generate_exit_signals(self, df):
        return df["macd"] < df["signal"]'''),
    "seasonality": ("Calendar effect (turn of the month)", '''class StarterStrategy(BaseSignalGenerator):
    """STARTER template: hold from the last trading day of each month through the first few
    trading days of the next. Replace with the calendar rule the source tests."""
    name = "Turn-of-month starter"
    params = {"days_after": 3}                          # STARTER default

    def calculate_indicators(self, df):
        month = df.index.to_period("M")
        dates = df.index.to_series()
        # the trading calendar is known in advance, so flagging month-end uses no price information
        df["last_day"] = dates == dates.groupby(month).transform("max")
        df["day_of_month"] = dates.groupby(month).cumcount() + 1
        return df

    def generate_entry_signals(self, df):
        return df["last_day"].astype(int)

    def generate_exit_signals(self, df):
        return df["day_of_month"] == self.params["days_after"]'''),
    "volatility": ("Volatility timing (VIX filter)", '''class StarterStrategy(BaseSignalGenerator):
    """STARTER template: be invested when volatility (VIX) is below its recent average, step
    aside when it spikes above. Uses the VIX close known at the same bar. Replace with the
    source's volatility signal."""
    name = "VIX-filter starter"
    params = {"window": 20}                              # STARTER default

    def calculate_indicators(self, df):
        df["vix_ma"] = df["vix"].rolling(self.params["window"]).mean()
        return df

    def generate_entry_signals(self, df):
        return (df["vix"] < df["vix_ma"]).astype(int)

    def generate_exit_signals(self, df):
        return df["vix"] > df["vix_ma"]'''),
    "pairs": ("Pairs trading (spread z-score)", '''class StarterStrategy(BaseSignalGenerator):
    """STARTER template on the price RATIO of two related stocks: short the ratio when it is
    stretched high, long when stretched low, exit at the mean. Replace with the paper's
    pair selection and hedge ratio (e.g. a rolling cointegration regression)."""
    name = "Pairs starter"
    params = {"window": 60, "entry_z": 2.0}             # STARTER defaults

    def calculate_indicators(self, df):
        m = df["close"].rolling(self.params["window"]).mean()
        s = df["close"].rolling(self.params["window"]).std()
        df["z"] = (df["close"] - m) / s
        return df

    def generate_entry_signals(self, df):
        z, e = df["z"], self.params["entry_z"]
        return pd.Series(np.where(z < -e, 1, np.where(z > e, -1, 0)), index=df.index)

    def generate_exit_signals(self, df):
        return df["z"].abs() < 0.25'''),
}
FAMILY_TO_TEMPLATE = {
    "momentum": "trend", "trend_following": "trend", "regime_macro": "trend", "allocation_portfolio": "trend",
    "factor_investing": "trend", "carry_term_structure": "trend", "event_driven": "trend",
    "sentiment_text": "trend", "microstructure_execution": "mean_reversion", "value_fundamental": "trend",
    "mean_reversion": "mean_reversion", "stat_arb_pairs": "pairs", "technical_indicators": "macd",
    "seasonality_calendar": "seasonality", "volatility": "volatility",
}
TEMPLATE_PRIORITY = ["pairs", "volatility", "seasonality", "mean_reversion", "macd", "trend"]

# verified implementations that replace the starter template for specific entries
EXAMPLES = {"oxfordstrat-gap-pattern": ("strategies/examples/gap_pattern_trend_filter.py", "GapPatternTrendFilter")}


def pick_template(families: list[str]) -> str:
    keys = {FAMILY_TO_TEMPLATE[f] for f in families if f in FAMILY_TO_TEMPLATE}
    return next((k for k in TEMPLATE_PRIORITY if k in keys), "trend")


def data_cell(template: str, assets: list[str]) -> str:
    if template == "pairs":
        return ('TICKER_A, TICKER_B = "KO", "PEP"        # two related stocks; try XOM/CVX, V/MA, GLD/GDX\n'
                'a, b = load_daily(TICKER_A)["close"], load_daily(TICKER_B)["close"]\n'
                'ratio = (a / b).dropna()\n'
                'data = pd.DataFrame({"open": ratio, "high": ratio, "low": ratio, "close": ratio, "volume": 0})\n'
                'data.tail()')
    ticker = "ES=F" if assets == ["futures"] else "SPY"
    note = ("E-mini S&P 500 continuous futures (Yahoo's rolled series)" if ticker == "ES=F"
            else "S&P 500 ETF; try QQQ, IWM, sector ETFs (XLK, XLE…), GLD or TLT")
    lines = [f'TICKER = "{ticker}"   # {note}', "data = load_daily(TICKER)"]
    if template == "volatility":
        lines.append('data["vix"] = load_daily("^VIX")["close"].reindex(data.index).ffill()')
    lines.append("data.tail()")
    return "\n".join(lines)


def _md(src: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": src.splitlines(keepends=True)}


def _code(src: str) -> dict:
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": src.splitlines(keepends=True)}


def _example_code(path: str) -> str:
    """Inline a verified example, dropping its package import so the notebook stays self-contained."""
    src = (REPO_ROOT / path).read_text(encoding="utf-8")
    src = re.sub(r"^from leptokurtic\.strategy_base import BaseSignalGenerator\n", "", src, flags=re.M)
    src = re.sub(r"^from __future__ import annotations\n", "", src, flags=re.M)
    src = re.sub(r"^import (numpy as np|pandas as pd)\n", "", src, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", src).strip()


def build_notebook(entry: dict, kind: str, site_url: str = "https://theleptokurtic.com") -> tuple[dict, str]:
    """Return (notebook_json, strategy_code) for a paper card dict or a review dict."""
    if kind == "paper":
        p, x, s = entry["paper"], entry["extraction"], entry["score"]
        title, url, families = p["title"], p["url"], x["families"]
        assets = [a for a in entry["triage"]["asset_classes"] if a in ("equities", "etfs", "futures")]
        page = f"{site_url}/paper/{entry['id']}.html"
        facts = []
        for key, label in [("sample_years", "Sample length (years)"), ("sharpe", "Reported Sharpe"),
                           ("t_stat", "t-statistic"), ("out_of_sample", "Out-of-sample test"),
                           ("transaction_costs", "Transaction costs"), ("code_url", "Authors' code")]:
            v = x[key]["value"]
            facts.append(f"| {label} | {'not stated' if v in (None, False) else ('yes' if v is True else v)} |")
        header = (f"# {title}\n\n**Source:** [{url}]({url})  \n**Catalog page:** [{page}]({page})  \n"
                  f"**Credibility grade:** {s['grade']} ({s['total']:.0f}/100"
                  f"{', provisional: scored from the abstract only' if s['coverage'] < 0.5 else ''})\n\n"
                  + (f"> {x['summary']}\n\n" if x.get("summary") else "")
                  + "| Fact from the paper | Value |\n|---|---|\n" + "\n".join(facts))
    else:
        title, url, families, assets = entry["title"], entry["url"], entry.get("families", []), ["futures"]
        page = f"{site_url}/review/{entry['id']}.html"
        header = (f"# {title}" + (f" ({entry['test']})" if entry.get("test") else "") +
                  f"\n\n**Independent review:** [{url}]({url}) (Oxford Capital Strategies, rating "
                  f"{entry.get('rating') or 'n/a'})  \n**Catalog page:** [{page}]({page})\n\n"
                  + (f"> {entry['summary']}\n\n" if entry.get("summary") else "")
                  + "Copyright © Oxford Capital Strategies Ltd. All rights reserved. Facts referenced for "
                    "informational purposes; code below is The Leptokurtic's own.")

    example = EXAMPLES.get(entry["id"])
    if example:
        strat_code = _example_code(example[0]) + f"\n\nstrategy = {example[1]}()"
        template_key, how = "example", ("This notebook uses a **verified implementation** that passes our "
                                        "look-ahead checks. Simplifications versus the source are listed in its docstring.")
    else:
        template_key = pick_template(families)
        name, code = TEMPLATES[template_key]
        strat_code = code + "\n\nstrategy = StarterStrategy()"
        how = (f"⚠️ **Starter template, not the paper's exact method.** We matched this entry to the *{name}* "
               "family and give you a clean, runnable baseline in the same family. Replace the parts marked "
               "`# STARTER` with the rules in the source, then rerun every cell.")

    cells = [
        _md(header + "\n\n---\n" + how),
        _md("## 1. Setup"), _code(SETUP), _code(IMPORTS),
        _md("## 2. Data\nFree daily data from Yahoo Finance. Good enough to learn with; see *survivorship bias* "
            f"in the [glossary]({site_url}/start.html#survivorship) before trusting results on individual stocks."),
        _code(data_cell(template_key if template_key != "example" else "trend", assets)),
        _md("## 3. The strategy\nEvery strategy follows the same three steps: indicators → entry signals → "
            "exit signals. The base class turns signals into positions and **delays them one day**, so we never "
            "trade on information we could not have had."),
        _code(BASE_CLASS), _code(strat_code),
        _md("## 4. Backtest after costs"), _code(BACKTEST),
        _md("## 5. Honesty checks"), _code(CHECKS),
        _md("## 6. Institutional verdict\nThe same battery the site uses for APPROVE / CONDITIONAL / REJECT: "
            "walk-forward re-optimisation, 21-day block-bootstrap Monte Carlo, a permutation test of signal timing, "
            f"and multiple-testing corrections (PBO, Deflated Sharpe, White's Reality Check). See the "
            f"[methodology]({site_url}/methodology.html)."), _code(VERDICT.replace("__REPO__", REPO)),
        _md("## 7. Orthogonality check\nIs this new information, or repackaged market, size, value and momentum "
            f"exposure? See *alpha after known factors* in the [learning path]({site_url}/start.html#factor_model)."),
        _code(ORTHO),
        _md(NEXT_STEPS),
    ]
    nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                       "language_info": {"name": "python"},
                                       "theleptokurtic": {"entry": entry["id"], "kind": kind, "template": template_key}},
          "nbformat": 4, "nbformat_minor": 5}
    return nb, strat_code


def write_notebook(nb: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

