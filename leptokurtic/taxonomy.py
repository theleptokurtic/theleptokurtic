"""Controlled vocabulary used by triage and extraction.

Everything here is plain data so contributors can extend it in a pull request without
touching pipeline code. Patterns are case-insensitive regular expressions matched on
title + abstract (+ arXiv comment).
"""

from __future__ import annotations

# --- Strategy families (what the signal is) --------------------------------------------
FAMILIES: dict[str, list[str]] = {
    "momentum": [r"\bmomentum\b", r"relative strength(?! index)"],
    "trend_following": [r"trend[- ]following", r"time[- ]series momentum", r"\bturtle\b",
                        r"moving average crossover", r"\bbreakout\b"],
    "mean_reversion": [r"mean[- ]revers", r"\breversal\b", r"overreaction", r"ornstein"],
    "stat_arb_pairs": [r"statistical arbitrage", r"\bstat[- ]?arb", r"pairs? trading",
                       r"co-?integrat", r"eigenportfolio"],
    "value_fundamental": [r"\bvalue (premium|factor|strateg)", r"book[- ]to[- ]market",
                          r"earnings yield", r"fundamental (analysis|data|signal)",
                          r"accruals?", r"(gross )?profitability (factor|premium|anomaly)"],
    "carry_term_structure": [r"\bcarry\b", r"term structure", r"roll yield", r"backwardation",
                             r"contango", r"basis (momentum|trading|spread|risk)"],
    "volatility": [r"\bvix\b", r"volatility (risk premium|trading|timing|targeting|managed)",
                   r"variance risk premium", r"low[- ]volatility"],
    "seasonality_calendar": [r"seasonal", r"calendar (effect|anomal)", r"turn[- ]of[- ]the[- ]month",
                             r"day[- ]of[- ]the[- ]week", r"january effect", r"overnight return"],
    "event_driven": [r"index (addition|inclusion|deletion|reconstitution)", r"additions? (and|&) remov",
                     r"earnings announcement", r"post[- ]earnings", r"\bmerger arbitrage\b",
                     r"membership changes"],
    "sentiment_text": [r"sentiment", r"\bnews\b", r"textual", r"social media", r"twitter",
                       r"\bfinbert\b", r"natural language"],
    "technical_indicators": [r"\bmacd\b", r"\brsi\b", r"relative strength index", r"technical (analysis|indicator|trading)",
                             r"bollinger", r"money flow index", r"chart pattern"],
    "factor_investing": [r"\bfactor (model|investing|zoo|premi)", r"cross[- ]section(al)? (of )?(stock )?returns?",
                         r"\banomal(y|ies)\b", r"long[- ]short portfolio", r"stock (ranking|selection)"],
    "allocation_portfolio": [r"asset allocation", r"portfolio (optimi[sz]ation|construction|selection)",
                             r"risk parity", r"sector rotation", r"\bmarkowitz\b", r"hierarchical risk"],
    "regime_macro": [r"\bregime", r"hidden markov", r"\bhmm\b", r"markov[- ]switching", r"macro(economic)?"],
    "microstructure_execution": [r"order book", r"market microstructure", r"optimal execution",
                                 r"high[- ]frequency", r"intraday", r"market making"],
}

# --- Methods (how the signal is built) -- used for overfitting-risk flags --------------
METHODS: dict[str, list[str]] = {
    "deep_learning": [r"deep (neural|learning)", r"\blstm\b", r"\btransformer", r"convolutional",
                      r"neural network", r"\bdnn\b", r"\bcnn\b"],
    "reinforcement_learning": [r"reinforcement learning", r"\bdqn\b", r"\bddpg\b", r"\bppo\b",
                               r"q-learning", r"policy gradient"],
    "llm": [r"large language model", r"\bllms?\b", r"\bgpt-?\d", r"\bfinbert\b"],
    "classical_ml": [r"random forest", r"\bxgboost\b", r"gradient boost", r"\bsvm\b", r"support vector",
                     r"logistic regression", r"k-means", r"machine learning"],
    "econometric": [r"\barima\b", r"\bgarch\b", r"regression", r"\bvar\b model", r"kalman"],
    "stochastic_control": [r"stochastic control", r"hamilton[- ]jacobi", r"\bhjb\b", r"viscosity solution",
                           r"free boundary"],
}
FLEXIBLE_METHODS = {"deep_learning", "reinforcement_learning", "llm"}

# --- Asset classes --------------------------------------------------------------------
ASSET_CLASSES: dict[str, list[str]] = {
    "equities": [r"\bstocks?\b", r"\bequit(y|ies)\b", r"s&p ?500", r"\bdow jones\b", r"\bnasdaq\b",
                 r"\bnyse\b", r"\bcrsp\b", r"\brussell\b", r"constituents", r"\bshares?\b"],
    "etfs": [r"\betfs?\b", r"exchange[- ]traded funds?", r"\bspy\b", r"sector funds?"],
    "futures": [r"\bfutures\b", r"\be-?mini\b", r"\bcommodit(y|ies)\b", r"\bcta\b", r"managed futures"],
    "options": [r"\boptions?\b(?! (to|for|of))", r"option prices", r"implied volatility", r"\bgreeks\b",
                r"\bstraddle", r"derivatives? pricing", r"super-?hedging"],
    "fx": [r"foreign exchange", r"\bforex\b", r"currenc(y|ies)", r"\bfx\b"],
    "crypto": [r"bitcoin", r"crypto", r"ethereum", r"blockchain"],
    "fixed_income": [r"\bbonds?\b", r"treasur(y|ies)", r"yield curve", r"fixed income", r"credit spread"],
}
IN_SCOPE_ASSETS = {"equities", "etfs", "futures"}
DEFERRED_ASSETS = {"options"}

# --- Region ---------------------------------------------------------------------------
US_MARKERS = [r"\bu\.?s\.?\b(?! dollar)", r"\bunited states\b", r"\bamerican\b", r"s&p ?500", r"s&p index",
              r"\bdow jones\b", r"\bnasdaq\b", r"\bnyse\b", r"\bamex\b", r"\bcrsp\b", r"\bcompustat\b",
              r"\brussell (1000|2000|3000)\b", r"\be-?mini\b", r"\bcme\b", r"\bcboe\b", r"\bvix\b", r"\bspy\b",
              r"\bwrds\b", r"\bgics\b"]
NON_US_MARKERS = [r"\bchin(a|ese)\b", r"\bcsi ?300\b", r"\bsse\b", r"shanghai", r"shenzhen", r"\ba-shares?\b",
                  r"nikkei", r"\bjapan", r"\bkorea", r"\bkospi\b", r"\bindia", r"\bnifty\b", r"\bsensex\b",
                  r"\bbrazil", r"\bftse\b", r"\bdax\b", r"\beuro ?stoxx\b", r"\btaiwan", r"hong kong",
                  r"\bvietnam", r"\bturk", r"\bindonesia", r"\bpakistan", r"\bnigeria", r"\bausx\b"]

# --- Relevance: is this an empirical, tradable strategy paper? ------------------------
RELEVANCE_POSITIVE = [r"trading strateg", r"\breturns?\b", r"\bperformance\b", r"\bbacktest", r"trading rule", r"\bportfolio", r"long[- ]short",
                      r"\banomal", r"\bfactor", r"predictab", r"\bsignal", r"\balpha\b", r"excess returns?",
                      r"sharpe", r"out[- ]of[- ]sample", r"risk[- ]adjusted", r"profitab", r"buy[- ]and[- ]hold",
                      r"annuali[sz]ed return", r"\bcagr\b", r"drawdown"]
RELEVANCE_EMPIRICAL = [r"empirical", r"historical (data|prices)", r"\bbacktest", r"out[- ]of[- ]sample",
                       r"\bdata (from|on|set)\b", r"\bdataset", r"from (19|20)\d\d", r"(19|20)\d\d\s*(-|to|–|through)\s*(19|20)\d\d",
                       r"\bdaily (data|returns)\b", r"we (apply|test|evaluate)", r"\bexperiments?\b",
                       r"\bevaluat(e|ed|es|ion)\b", r"\b(news|price|market) (data|archives|series)\b",
                       r"constituents", r"\bdata\b"]
NON_STRATEGY = {
    "survey_or_book": [r"\bthis book\b", r"\bsurvey\b", r"\btextbook\b", r"literature review"],
    "software_library": [r"\blibrary\b.*(open[- ]source|python)", r"\bframework\b for (beginners|developers)"],
    "pure_theory": [r"we prove", r"existence and uniqueness", r"closed[- ]form solution"],
    "simulation_only": [r"agent[- ]based simulation", r"simulated (market|data) only", r"artificial market"],
    "pricing_or_hedging": [r"derivatives? pricing", r"hedging strateg", r"model[- ]free valuation"],
}

# --- Extraction patterns ---------------------------------------------------------------
OOS_PATTERNS = [r"out[- ]of[- ]sample", r"hold[- ]?out", r"\btest (period|set|sample)\b", r"forward[- ]test"]
WALK_FORWARD_PATTERNS = [r"walk[- ]forward", r"rolling[- ]window (re)?estimat", r"expanding window",
                         r"non[- ]anticipative", r"\brecursive(ly)? (estimat|forecast)"]
MULTIPLE_TESTING_PATTERNS = [r"deflated sharpe", r"probability of backtest overfitting", r"\bpbo\b",
                             r"reality check", r"\bspa test\b", r"superior predictive ability", r"bonferroni",
                             r"false discovery", r"multiple (hypothesis )?testing", r"data[- ]snooping",
                             r"data[- ]mining (bias|adjust)"]
COST_PATTERNS = [r"transaction costs?", r"trading costs?", r"\bcommissions?\b", r"\bslippage\b",
                 r"bid[- ]ask", r"net of (fees|costs)", r"after (transaction |trading )?costs", r"market impact",
                 r"costs? of \d", r"\d+\s*(bps|basis points) (per|round|one-way)"]
CAPACITY_PATTERNS = [r"\bcapacity\b", r"\bliquidity\b", r"\bliquid\b", r"market impact", r"\bscalab"]
DATA_PUBLIC_PATTERNS = [r"publicly available", r"open data", r"freely (available|downloadable)",
                        r"yahoo finance", r"kenneth french", r"\bfred\b", r"common crawl"]
