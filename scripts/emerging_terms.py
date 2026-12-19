"""Write catalog/glossary/emerging.json: newer quant-research terms that standard glossaries lack.

Definitions are The Leptokurtic's own words (CC BY 4.0, unlike the main glossary). `pattern` finds the term in
paper titles, open abstracts and quoted facts so each entry can show "seen in N papers". Run, then rebuild.
"""

import json
from pathlib import Path

T = [
    # term, category, pattern, definition
    ("Combinatorial purged cross-validation (CPCV)", "stats", r"combinatorial(ly)? purged|\bcpcv\b",
     "A way to test a strategy on many train/test splits of the same history instead of one. Observations whose labels "
     "overlap the test period are removed (purged) from training, and a gap (embargo) follows each test block, so no "
     "information leaks across the split. Produces a distribution of out-of-sample results rather than a single path."),
    ("Purged k-fold cross-validation", "stats", r"purged (k-?fold|cross)",
     "k-fold cross-validation adapted to time series: training observations whose outcome windows overlap the test fold "
     "are dropped, because ordinary k-fold lets the model see the answers through overlapping labels."),
    ("Embargo (cross-validation)", "stats", r"\bembargo(ed)? (period|gap)|with an embargo",
     "A buffer of observations skipped right after each test fold. Serial correlation means the days just after the "
     "test window still carry its information; the embargo stops them from leaking into training."),
    ("Meta-labeling", "strategy", r"meta-?label",
     "A two-stage model: a primary model decides the direction of a trade, and a secondary machine-learning model "
     "decides whether to take it and how large. It separates finding opportunities from sizing them, which often "
     "improves precision."),
    ("Triple-barrier method", "strategy", r"triple[- ]barrier",
     "A way to label trades for machine learning. Each trade ends at whichever is hit first: a profit-take level, a "
     "stop-loss level, or a time limit. The label records which barrier was hit, so it reflects how trades really exit."),
    ("Fractional differentiation", "stats", r"fractional(ly)? differen",
     "Differencing a price series by a fraction (e.g. 0.4) instead of a whole step. Enough to make the series "
     "stationary for modelling while keeping more of its memory than ordinary returns do."),
    ("Nested clustered optimization (NCO)", "risk", r"nested clustered optimi|\bnco\b",
     "Portfolio optimisation that first clusters similar assets, optimises inside each cluster, then allocates across "
     "clusters. It tames the instability of mean-variance weights when assets are highly correlated."),
    ("Conformal prediction", "stats", r"conformal (prediction|inference)",
     "A method that wraps any forecasting model with prediction intervals carrying a guaranteed coverage rate (e.g. 90%), "
     "using only the assumption that past and future errors are exchangeable. Used to size positions by forecast confidence."),
    ("Transformer (model)", "tech", r"\btransformers?\b(?! oil)",
     "A neural-network architecture built on attention, which weighs every point in a sequence against every other. "
     "It powers large language models and is now applied to price, order-book and text data. Prone to overfitting on "
     "short financial samples."),
    ("Large language model (LLM)", "tech", r"large language models?|\bllms?\b",
     "A very large transformer trained on text that can read and generate language. In trading research LLMs score "
     "news and filings for sentiment, extract facts, or act as agents that propose trades. Results are sensitive to "
     "look-ahead: a model trained on later text may already 'know' the outcome."),
    ("Agentic trading", "tech", r"agentic|llm[- ]?(based )?agents?|trading agents?",
     "Systems in which AI agents (usually LLMs with tools) research, decide and execute trades in a loop. Newer than the "
     "evidence: few published tests control for look-ahead, costs and multiple testing."),
    ("Hawkes process", "stats", r"hawkes",
     "A self-exciting point process: each event (a trade, a jump, a news item) raises the probability of more events "
     "soon after. Captures clustering in order flow and volatility."),
    ("Rough volatility", "risk", r"rough volatility|rough (heston|bergomi)",
     "The finding that volatility moves far more erratically over short horizons than classic models assume, best "
     "described by fractional processes with a low Hurst exponent (about 0.1). Improves option pricing and volatility forecasts."),
    ("Order flow imbalance (OFI)", "market", r"order[- ]flow imbalance|\bofi\b",
     "The net pressure of buy versus sell orders at the best bid and ask over a short window. One of the strongest "
     "predictors of very short-term price moves."),
    ("VPIN", "market", r"\bvpin\b|volume[- ]synchroni[sz]ed probability of informed",
     "Volume-synchronized probability of informed trading: estimates the share of trading that comes from informed "
     "traders using volume buckets instead of clock time. Proposed as an early warning of liquidity crises."),
    ("q-factor model", "factor", r"\bq-?factor\b|\bq5\b",
     "Hou, Xue and Zhang's asset-pricing model with market, size, investment and profitability factors (plus expected "
     "growth in the q5 version), derived from firms' investment decisions. A tough benchmark for new anomalies."),
    ("Volatility-managed portfolio", "risk", r"volatility[- ]managed",
     "A portfolio that scales exposure down when recent volatility is high and up when it is low. Moreira and Muir "
     "(2017) report higher Sharpe ratios for many factors; later work debates how much survives costs and out of sample."),
    ("Intraday momentum", "strategy", r"intraday momentum",
     "The tendency for the first half-hour return of the trading day to predict the last half-hour return, linked to "
     "late-day hedging and rebalancing flows."),
    ("Overnight return", "market", r"overnight returns?|night(-| )time returns?",
     "The return from one day's close to the next day's open. Many US equity premia have historically accrued overnight "
     "rather than during trading hours, a pattern studied as the 'overnight anomaly'."),
    ("Post-earnings announcement drift (PEAD)", "strategy", r"post[- ]earnings[- ]announcement drift|\bpead\b",
     "Prices keep moving in the direction of an earnings surprise for weeks after the announcement. One of the oldest "
     "and most replicated anomalies, though weaker in recent decades."),
    ("Accrual anomaly", "factor", r"accruals? anomal",
     "Firms whose earnings rely heavily on accounting accruals rather than cash flow tend to underperform (Sloan 1996). "
     "Thought to reflect investors overweighting the less persistent accrual part of earnings."),
    ("Variance risk premium (VRP)", "risk", r"variance risk premi|volatility risk premi|\bvrp\b",
     "The gap between implied variance (from options) and the variance later realised. Usually positive: option buyers "
     "pay for insurance. It predicts equity returns and underlies volatility-selling strategies."),
    ("Basis momentum", "strategy", r"basis momentum",
     "A commodity-futures signal: the difference in momentum between first- and second-nearby contracts. It captures "
     "changes in the term structure and predicts returns beyond plain momentum and carry."),
    ("Spanning test", "stats", r"spanning (test|regression)",
     "A regression asking whether a new factor's returns are fully explained ('spanned') by existing factors. A "
     "significant intercept means the new factor adds information: it is partly orthogonal."),
    ("GRS test", "stats", r"\bgrs\b|gibbons,? ross,? and shanken",
     "Gibbons-Ross-Shanken test: checks whether a factor model's alphas on a set of test portfolios are jointly zero. "
     "Rejection means the model leaves returns unexplained."),
    ("Fama-MacBeth regression", "stats", r"fama[- ]macbeth",
     "A two-step method: run a cross-sectional regression of returns on characteristics each period, then average the "
     "coefficients over time. Standard for testing whether a characteristic is priced."),
    ("Orthogonalization", "stats", r"orthogonali[sz]",
     "Removing from one variable the part explained by others (by regression, or Gram-Schmidt), leaving only new "
     "information. Used to combine signals without double-counting and to measure a strategy's alpha after known factors."),
    ("Walk-forward efficiency (WFE)", "stats", r"walk[- ]forward efficiency",
     "Annualised out-of-sample return divided by annualised in-sample return across walk-forward windows. Above 0.5 "
     "suggests the strategy keeps a good part of its edge when parameters are chosen without hindsight."),
    ("Superior predictive ability (SPA) test", "stats", r"superior predictive ability|\bspa test",
     "Hansen's refinement of White's Reality Check: tests whether the best of many strategies beats a benchmark after "
     "accounting for the search, with better power when many poor strategies are included."),
    ("Model confidence set", "stats", r"model confidence set",
     "A set of models that contains the best one with a chosen probability (Hansen, Lunde and Nason 2011). Instead of "
     "crowning one winner, it shows which models cannot be told apart."),
    ("Wavelet transform", "stats", r"wavelets?",
     "Splits a time series into components at different time scales (minutes to months) while keeping when they "
     "happen. Used to separate noise from trend and to study relationships that differ by horizon."),
    ("LSTM (long short-term memory)", "tech", r"\blstm\b|long short[- ]term memory",
     "A recurrent neural network with gates that decide what to remember, popular for sequence forecasting before "
     "transformers. Frequently overfits on financial data unless validated carefully."),
    ("Graph neural network (GNN)", "tech", r"graph neural|\bgnn\b|graph convolution",
     "A neural network that learns over a graph, e.g. stocks linked by supply chains, sectors or correlations, so "
     "information flows between related assets."),
    ("Attention mechanism", "tech", r"attention mechanism|self-attention|attention-based",
     "The part of a transformer that decides how much each input point should influence each output, letting a model "
     "focus on the most relevant days, words or assets."),
    ("SHAP values", "tech", r"\bshap\b|shapley additive",
     "A method for explaining a machine-learning model's prediction by attributing it to each input feature, based on "
     "Shapley values from game theory. Shows which signals drive a model's trades."),
    ("Nowcasting", "market", r"nowcast",
     "Estimating the current state of the economy or a company before official data is released, using timely "
     "proxies such as card spending, shipping or search data."),
    ("Regime switching", "strategy", r"regime[- ]switch",
     "Models in which markets move between hidden states (e.g. calm and turbulent) with different return and risk "
     "behaviour. Strategies change allocation when the estimated regime changes."),
    ("Publication bias", "general", r"publication bias|file[- ]drawer",
     "Journals publish significant results more readily than null ones, so the published record overstates how often "
     "anomalies work. One reason anomaly returns fall after publication."),
    ("p-hacking", "stats", r"p-?hacking|specification search",
     "Trying many specifications, samples or variables until one is statistically significant, then reporting only "
     "that one. Produces results that do not replicate; corrected for with multiple-testing adjustments."),
    ("Signature method (path signatures)", "stats", r"path signatures?|signature (method|transform|kernel)",
     "A way to summarise a path (a price series over time) by a sequence of iterated integrals that captures its shape "
     "and ordering. Used as features for machine learning and for generating realistic market scenarios."),
    ("Optimal transport", "stats", r"optimal transport|wasserstein",
     "Mathematics of moving one probability distribution into another at minimum cost. Gives robust distances between "
     "return distributions (Wasserstein distance) and is used in robust portfolio optimisation and scenario generation."),
    ("Diffusion model (generative)", "tech", r"diffusion models?|score-based generative",
     "A generative AI model that learns to turn noise into realistic data step by step. Used to create synthetic market "
     "data for stress tests. Not to be confused with diffusion processes in stochastic calculus."),
    ("Synthetic data", "tech", r"synthetic (data|market data|price paths)",
     "Artificial price or order-book data generated to mimic real markets, used to test strategies on many more "
     "scenarios than history offers. Only as useful as the realism of the generator."),
    ("Stationary bootstrap", "stats", r"stationary bootstrap",
     "A block bootstrap with random block lengths (Politis and Romano 1994), which keeps serial dependence in the "
     "data while producing stationary resampled series. Used in White's Reality Check and SPA tests."),
    ("Quickest detection", "stats", r"quickest detection|disorder problem",
     "Detecting a change in a process (e.g. a strategy's edge disappearing) as fast as possible while limiting false "
     "alarms. Classic theory by Shiryaev and Page (CUSUM); applied to monitoring live strategies."),
    ("Optimal stopping", "stats", r"optimal stopping",
     "Choosing the best time to act (exit a trade, exercise an option) to maximise an expected reward. The mathematics "
     "behind American option exercise and many exit rules."),
    ("Entropy pooling", "risk", r"entropy pooling",
     "Meucci's method for blending views with a prior distribution of returns by changing scenario probabilities as "
     "little as possible (minimum relative entropy). A flexible generalisation of Black-Litterman."),
    ("Random matrix theory", "stats", r"random matrix theory|marchenko[- ]pastur",
     "Mathematics describing the eigenvalues of large random matrices. Used to clean correlation matrices: eigenvalues "
     "inside the Marchenko-Pastur band are treated as noise before building portfolios."),
    ("Alpha decay (post-publication)", "general", r"post[- ]publication|after publication",
     "The drop in an anomaly's returns once it is published and traded on. McLean and Pontiff (2016) estimate returns "
     "fall by about a third after publication, part statistical bias and part arbitrage."),
]


def main():
    out = [{"term": t, "category": c, "pattern": p, "definition": d, "source": "The Leptokurtic", "new": True}
           for t, c, p, d in T]
    path = Path(__file__).resolve().parents[1] / "catalog" / "glossary" / "emerging.json"
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(out)} emerging terms -> {path}")


if __name__ == "__main__":
    main()
