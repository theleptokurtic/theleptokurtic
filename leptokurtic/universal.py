"""The universal backtest template: one notebook, two kinds of strategy, the same test for S&P 500 and Nasdaq-100."""

from __future__ import annotations

import re
from pathlib import Path

INSTALL = '%pip install -q "theleptokurtic[data] @ git+https://github.com/{repo}" matplotlib'

INTRO = """# Universal backtest template

**One test for any daily strategy, on the S&P 500 and the Nasdaq-100.** From [The Leptokurtic]({site}).

Most trading rules make one of two bets:

| Type | The bet | Typical rules |
|---|---|---|
| **Mean reversion** | Prices snap back after a stretch | Bollinger bands, RSI dips, pairs |
| **Autoregression** | The past predicts the next move; usually, moves continue | Trend following, momentum, AR models |

*For the statistically minded: both are autoregressive. A positive coefficient means moves continue, a negative one
means they reverse. Step 4 measures which one your market shows.*

**How to use it:** press *Runtime → Run all*. Then change the settings in step 1 and run again.

> Educational research, not investment advice. The example rules come from textbooks, and the test often rejects them.
> A pass here is a reason to look closer, never a reason to trade."""

SETTINGS = '''# STEP 1 - SETTINGS. Change these, then Runtime > Run all.
STRATEGY = "mean reversion"      # "mean reversion", "autoregression" or "my rules"

MARKETS = {
    "S&P 500": "SPY",            # exchange-traded fund that follows the S&P 500 (as ES futures do)
    "Nasdaq-100": "QQQ",         # exchange-traded fund that follows the Nasdaq-100 (as NQ futures do)
}
START = "2000-01-01"

COMMISSION_BPS = 10              # cost per trade, in hundredths of a percent
SPREAD_BPS = 5
SLIPPAGE_BPS = 2

VERSIONS_TRIED = 1               # be honest: how many settings and rules have you tried so far, counting this one?'''

DATA = '''# STEP 2 - DATA. Free daily prices from Yahoo Finance, adjusted for dividends and splits.
import pandas as pd
import matplotlib.pyplot as plt
from leptokurtic.data.providers import get_provider
from leptokurtic.runner import adjusted_bars

def check(df, name):
    """Stop early if the prices look wrong."""
    problems = []
    if df[["open", "high", "low", "close"]].isna().any().any(): problems.append("missing prices")
    if df.index.duplicated().any(): problems.append("duplicate dates")
    if (df["low"] > df[["open", "close"]].min(axis=1) * 1.001).any(): problems.append("low above open or close")
    if (df["high"] < df[["open", "close"]].max(axis=1) * 0.999).any(): problems.append("high below open or close")
    if (df["close"].pct_change(fill_method=None).abs() > 0.35).any(): problems.append("a one-day move above 35%")
    gap = df.index.to_series().diff().dt.days.max()
    if gap > 7: problems.append(f"a gap of {gap:.0f} days")
    print(f"{name}: {len(df):,} days, {df.index[0].date()} to {df.index[-1].date()}",
          "- PROBLEMS: " + "; ".join(problems) if problems else "- data looks fine")
    if df.attrs.get("dropped"): print("   removed days with a missing price:", ", ".join(df.attrs["dropped"]))

data = {}
for name, ticker in MARKETS.items():
    data[name] = adjusted_bars(get_provider(), ticker).loc[START:]
    check(data[name], f"{name} ({ticker})")'''

CHARACTER = '''# STEP 4 - WHAT KIND OF MARKET IS IT? Do moves continue, or snap back?
for name, df in data.items():
    print(f"\\n{name}")
    display(market_character(df).round(3))'''

TEST = '''# STEP 5 - THE TEST. The same checks this site uses for published papers. Takes a minute or two.
from leptokurtic.validation import CostModel, validate, strategy_returns

rule = RULES[STRATEGY]
costs = CostModel(commission_bps=COMMISSION_BPS, spread_bps=SPREAD_BPS, slippage_bps=SLIPPAGE_BPS)
reports = {name: validate(rule, df, costs=costs, universe=name) for name, df in data.items()}

def row(rep):
    r = rep.result
    num = lambda x, f: "-" if x is None else format(x, f)
    return {"Verdict": r.verdict, "Sharpe, unseen last 20%": num(r.oos_sharpe, ".2f"),
            "Buy and hold, same period": num(r.benchmark_oos_sharpe, ".2f"),
            "Worst drawdown": num(r.max_drawdown, ".0%"),
            "Walk-forward efficiency": num(r.walk_forward_efficiency, ".2f"),
            "Worthless rule does this well (p)": num(r.mc_p_value, ".3f"),
            "Random timing does this well (p)": num(r.permutation_p, ".3f")}

print(f"{rule.name}, settings {rule.params}\\n")
display(pd.DataFrame({name: row(rep) for name, rep in reports.items()}))
for name, rep in reports.items():
    print(f"\\n{name}: {rep.result.verdict}")
    for reason in rep.result.verdict_reasons + rep.red_flags: print("  -", reason)
if VERSIONS_TRIED > 1:
    print(f"\\nYou have tried {VERSIONS_TRIED} versions. If none of them worked, the chance that at least one still "
          f"looks good at the 5% level is up to {1 - 0.95 ** VERSIONS_TRIED:.0%}.")'''

PLOT = '''# STEP 6 - PICTURES. Growth of $1 after costs. The shaded part is data the rule was not tuned on.
fig, axes = plt.subplots(len(data), 1, figsize=(10, 4 * len(data)), squeeze=False)
for ax, (name, df) in zip(axes[:, 0], data.items()):
    net, pos = strategy_returns(rule(), df, costs)
    (1 + net).cumprod().plot(ax=ax, label=f"{rule.name}, after costs", color="#6d28d9")
    hold = df["close"].pct_change(fill_method=None).fillna(0)
    (1 + hold).cumprod().plot(ax=ax, label="Buy and hold", color="#94a3b8")
    ax.axvspan(net.index[int(len(net) * 0.8)], net.index[-1], color="#f59e0b", alpha=0.12, label="Unseen last 20%")
    ax.set_yscale("log"); ax.set_title(f"{name}: invested {(pos != 0).mean():.0%} of days"); ax.set_xlabel("")
    ax.legend(loc="upper left")
plt.tight_layout(); plt.show()'''

OUTRO = """## Before you believe a good result

1. **Does it work on both markets?** A rule that works on only one is more likely to be luck. The two indexes also share
   many of the same stocks, so passing both is weaker proof than it looks.
2. **Does it beat simply holding the index?** Compare the first two numbers in the table.
   The two p rows say how often a rule with no edge, or random timing, would look at least this good. Lower is better,
   and below 0.05 is the usual bar. They are not the chance that your rule is luck.
3. **How many versions did you try?** Each try raises the chance of a lucky winner. Update `VERSIONS_TRIED`.
4. **You can only use the last 20% once.** After you have seen it and changed the rule, it is no longer unseen.

**What this template does not cover:** ES and NQ futures themselves (contract rolls, margin and trading outside
market hours), intraday rules, or baskets of single stocks, which need data that includes delisted companies. Trades
are assumed to fill at the closing price, which is slightly optimistic.
Full method: [methodology page]({site}/methodology.html)."""


def rules_source() -> str:
    """The example rules, exactly as tested, ready to edit in the notebook."""
    src = (Path(__file__).parent / "universal_rules.py").read_text(encoding="utf-8")
    src = re.sub(r'^""".*?"""\n+', "", src, count=1, flags=re.S).replace("from __future__ import annotations\n\n", "")
    return ("# STEP 3 - THE RULES: two examples, and a blank one for yours (see MyRules).\n" + src).rstrip()


def build_universal(repo: str, site_url: str = "https://theleptokurtic.com") -> dict:
    from leptokurtic.notebooks import _code, _md

    cells = [_md(INTRO.format(site=site_url)), _code("# Run this once\n" + INSTALL.format(repo=repo)), _code(SETTINGS),
             _code(DATA),
             _md("## Step 3: the rules\n\nThe next cell holds the rules. To test your own idea, change the three lines "
                 "marked "
                 "`CHANGE ME` in **MyRules**, set `STRATEGY = \"my rules\"` in step 1, and run everything again. "
                 "Use only information known at each day's close: the template trades on the next bar, and checks "
                 "that no future data leaks in."),
             _code(rules_source()), _code(CHARACTER), _code(TEST), _code(PLOT), _md(OUTRO.format(site=site_url))]
    for i, c in enumerate(cells):
        c["id"] = f"universal-{i}"
    kernel = {"display_name": "Python 3", "language": "python", "name": "python3"}
    return {"cells": cells, "nbformat": 4, "nbformat_minor": 5,
            "metadata": {"kernelspec": kernel, "language_info": {"name": "python"},
                         "theleptokurtic": {"template": "universal"}}}
