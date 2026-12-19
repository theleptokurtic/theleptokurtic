"""Plain-English glossary used for hover/tap definitions and the Start Here page.

Each entry: short (one line, shown in tooltips) and long (shown on the Start page).
Written for someone new to quant trading; precise enough for practitioners.
"""

from __future__ import annotations

GLOSSARY: dict[str, dict[str, str]] = {
    "backtest": {
        "term": "Backtest",
        "short": "Running a trading rule on past prices to see how it would have done.",
        "long": "A simulation of a trading rule on historical data. It tells you how the rule would have "
                "performed if you had followed it, not how it will perform. Every backtest is designed with "
                "hindsight, which is why the rest of this glossary exists.",
    },
    "sharpe": {
        "term": "Sharpe ratio",
        "short": "Return per unit of risk: average excess return divided by its volatility (annualised).",
        "long": "Average return above cash divided by the standard deviation of returns, usually annualised. "
                "Around 0.5 is typical for a stock index; above 1.0 after costs is rare and worth scrutiny; "
                "above 2.0 on daily data usually means something is wrong with the test.",
    },
    "t_stat": {
        "term": "t-statistic",
        "short": "How many standard errors a result is from zero. Bigger = less likely to be luck.",
        "long": "Measures how confident we can be that an average return is not zero. t > 2 is the textbook "
                "5% significance level, but because thousands of strategies have been tried, Harvey, Liu & "
                "Zhu (2016) argue new factors should clear t > 3. A rough link: t ≈ Sharpe × √years.",
    },
    "in_sample": {
        "term": "In-sample",
        "short": "The data used to design or tune a strategy.",
        "long": "The period you used to choose the rule and its settings. Performance here is always flattering, "
                "because the rule was fitted to it.",
    },
    "out_of_sample": {
        "term": "Out-of-sample",
        "short": "Data the strategy never saw while it was being designed. The honest test.",
        "long": "A period held back and only used once the rule is frozen. If performance collapses here, the "
                "in-sample result was probably fitted to noise.",
    },
    "walk_forward": {
        "term": "Walk-forward",
        "short": "Re-fit on a rolling past window, test on the next unseen window, repeat.",
        "long": "Train on, say, 1 year, test on the next quarter, roll forward a month and repeat. It mimics how "
                "you would actually run a strategy and produces many out-of-sample tests instead of one. "
                "Walk-forward efficiency (out-of-sample ÷ in-sample performance) above 0.5 is a good sign.",
    },
    "look_ahead": {
        "term": "Look-ahead bias",
        "short": "Accidentally using information from the future in a backtest.",
        "long": "The most common backtest bug: e.g. trading at today's close on a signal that needs today's close, "
                "using a full-sample average, or shift(-1). It makes almost any idea look brilliant. Every "
                "notebook here includes a truncation test that catches it.",
    },
    "overfitting": {
        "term": "Overfitting",
        "short": "A rule tuned so closely to past data that it captures noise, not a real effect.",
        "long": "The more settings you try, the more likely the best one is lucky. Flexible models (deep "
                "learning, reinforcement learning) on short samples are especially prone to it.",
    },
    "factor_model": {
        "term": "Alpha after known factors (orthogonality)",
        "short": "Return left over once the market, size, value, momentum and similar factors are taken out.",
        "long": "Much of what looks like skill is exposure you could buy cheaply in a factor fund. Regress the "
                "strategy's returns on known factors (CAPM, Fama-French 3 or 5, Carhart momentum, the q-factor "
                "model): the betas show which exposures it carries, R-squared how much they explain, and the "
                "alpha with its t-statistic what is genuinely new. A strategy with low R-squared is called "
                "orthogonal to the factors. Every notebook on this site runs this check.",
    },
    "multiple_testing": {
        "term": "Multiple testing",
        "short": "Trying many strategies makes some look good by pure chance; the bar must rise.",
        "long": "Test 100 random strategies and about 5 will look significant at the 5% level. Corrections such "
                "as the Deflated Sharpe Ratio, White's Reality Check or the Probability of Backtest Overfitting "
                "adjust for how many things were tried.",
    },
    "pbo": {
        "term": "PBO",
        "short": "Probability of Backtest Overfitting: how often the best in-sample choice underperforms out-of-sample.",
        "long": "From Bailey, Borwein, López de Prado & Zhu. Split the data many ways; count how often the "
                "configuration that wins in-sample ends up below median out-of-sample. Below 0.2 is reassuring.",
    },
    "transaction_costs": {
        "term": "Transaction costs",
        "short": "Commissions, bid-ask spread, slippage and market impact paid on every trade.",
        "long": "A strategy that trades often can be profitable before costs and lose money after them. Novy-Marx "
                "& Velikov (2016) show many published anomalies shrink sharply once costs are included.",
    },
    "drawdown": {
        "term": "Max drawdown",
        "short": "The largest peak-to-trough fall in the equity curve.",
        "long": "How much you would have lost from the best point to the worst point that followed. A practical "
                "measure of pain: most investors abandon strategies during deep drawdowns.",
    },
    "momentum": {
        "term": "Momentum",
        "short": "Assets that went up recently tend to keep going up for a while (and vice versa).",
        "long": "Cross-sectional momentum buys recent winners and sells losers; time-series momentum (trend "
                "following) goes long what is rising and short what is falling. One of the most replicated "
                "effects in finance.",
    },
    "mean_reversion": {
        "term": "Mean reversion",
        "short": "Prices that moved far from normal tend to drift back.",
        "long": "The opposite bet to momentum, usually over shorter horizons: buy after sharp falls, sell after "
                "sharp rises. Pairs trading is mean reversion on the spread between two related assets.",
    },
    "survivorship": {
        "term": "Survivorship bias",
        "short": "Testing only on assets that still exist today, ignoring the ones that died.",
        "long": "Free data sources list today's tickers. Companies that went bankrupt or were delisted are "
                "missing, which makes past returns look better than they were.",
    },
    "credibility": {
        "term": "Credibility score",
        "short": "Our 0–100 rating of how much to trust a paper's evidence (not its future returns).",
        "long": "Computed by fixed rules from six components: evidence strength, sample length, validation, "
                "implementability, transparency and peer review. Dashed grades are provisional: scored from the "
                "abstract only.",
    },
}

LEARNING_PATH = [
    ("What a backtest can and cannot tell you", ["backtest", "in_sample", "out_of_sample"]),
    ("Measuring performance", ["sharpe", "drawdown", "t_stat"]),
    ("The three ways backtests lie", ["look_ahead", "overfitting", "survivorship"]),
    ("Making results honest", ["walk_forward", "multiple_testing", "pbo", "transaction_costs", "factor_model"]),
    ("Two ideas behind most strategies", ["momentum", "mean_reversion"]),
    ("Reading this site", ["credibility"]),
]
