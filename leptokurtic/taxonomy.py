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

# --- Strategy types: the two bets most trading rules make ------------------------------
# Both are autoregressive in the statistical sense (the sign of the coefficient differs); the names follow common use.
STRATEGY_TYPES: dict[str, dict] = {
    "mr": {"label": "Mean reversion", "bet": "Prices snap back after a stretch.",
           "families": ["mean_reversion", "stat_arb_pairs"]},
    "ar": {"label": "Autoregression", "bet": "The past predicts the next move, and moves tend to continue.",
           "families": ["trend_following", "momentum"]},
}


def strategy_types(families: list[str]) -> list[str]:
    """Which of the two bets a paper is about: one, both, or neither."""
    return [k for k, t in STRATEGY_TYPES.items() if set(families) & set(t["families"])]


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
US_MARKERS = [r"\bu\.?s\.?\b(?! dollar)", r"\bunited states\b", r"(?<!latin )(?<!south )(?<!central )\bamerican\b", r"s&p ?500", r"s&p index",
              r"\bdow jones\b", r"\bnasdaq\b", r"\bnyse\b", r"\bamex\b", r"\bcrsp\b", r"\bcompustat\b",
              r"\brussell (1000|2000|3000)\b", r"\be-?mini\b", r"\bcme\b", r"\bcboe\b", r"\bvix\b", r"\bspy\b",
              r"\bwrds\b", r"\bgics\b"]
NON_US_MARKERS = [r"\bchin(a|ese)\b", r"\bcsi ?300\b", r"\bsse\b", r"shanghai", r"shenzhen", r"\ba-shares?\b",
                  r"nikkei", r"\bjapan", r"\bkorea", r"\bkospi\b", r"\bindia", r"\bnifty\b", r"\bsensex\b",
                  r"\bbrazil", r"\bftse\b", r"\bdax\b", r"\beuro ?stoxx\b", r"\btaiwan", r"hong kong",
                  r"\bvietnam", r"\bturk", r"\bindonesia", r"\bpakistan", r"\bnigeria", r"\basx\b", r"\bausx\b",
                  # Europe, Russia, Americas ex-US, Africa, Middle East, Oceania
                  r"\bwarsaw\b", r"\bpoland\b", r"\bpolish\b", r"\bwig ?20\b", r"\bgerman", r"\bfrance\b",
                  r"\bfrench (stock|market|firms?)", r"\bital(y|ian)\b", r"\bspain\b", r"\bspanish\b",
                  r"\bgreece\b", r"\bgreek\b", r"\bportug", r"\bswiss\b", r"\bswitzerland\b", r"\bnordic\b",
                  r"\bswed(en|ish)\b", r"\bnorw", r"\bdenmark\b", r"\bdanish\b", r"\bfinland\b", r"\bnetherlands\b",
                  r"\bdutch\b", r"\bbelgi", r"\baustria", r"\bczech", r"\bhungar", r"\bromania", r"\bcroatia",
                  r"\bu\.?k\.?\b", r"\bunited kingdom\b", r"\bbritish\b", r"\blondon stock", r"\beurope(an)? (stock|equity|market)s?",
                  r"\beurozone\b", r"\brussia", r"\bmoex\b", r"\bukrain", r"\bkazakh", r"\bchile", r"\bargentin",
                  r"\bmexic", r"\bcolombia", r"\bperu\b", r"\bperuvian\b", r"\blatin america", r"\bcanad(a|ian)\b",
                  r"\btsx\b", r"\baustralia", r"\bnew zealand", r"\bsouth africa", r"\begypt", r"\bkenya",
                  r"\bmorocc", r"\bsaudi", r"\btadawul\b", r"\bgcc\b", r"\bgulf (cooperation|stock)", r"\bqatar",
                  r"\bkuwait", r"\bdubai\b", r"\babu dhabi", r"\bisrael", r"\biran", r"\bjordan\b", r"\bmalaysia",
                  r"\bthai(land)?\b", r"\bsingapore", r"\bphilippin", r"\bbangladesh", r"\bsri lank", r"\bemerging markets?\b",
                  r"\bfrontier markets?\b", r"\bbursa\b", r"\bbovespa\b", r"\bibovespa\b", r"\bjse\b"]

# --- Crypto: out of scope unless the paper is really about US stocks, ETFs or futures --------------------
CRYPTO_MARKERS = [r"\bcrypto", r"\bbitcoin\b", r"\bbtc\b", r"\bethereum\b", r"\beth\b", r"\baltcoins?\b",
                  r"\bstablecoins?\b", r"\bdefi\b", r"\bperpetual (futures|swaps?|contracts?)\b", r"\bperps?\b",
                  r"\bbinance\b", r"\bokx\b", r"\bbybit\b", r"\bcoinbase\b", r"\bblockchain\b", r"\btokens?\b(?! ?bucket)"]
# words in a title that show the subject is still US-tradable stocks/ETFs/futures (e.g. "crypto ETFs", "crypto-equity")
TITLE_IN_SCOPE = [r"\bstocks?\b", r"\bequit", r"s&p", r"\betfs?\b", r"\bexchange[- ]traded", r"\bnasdaq\b",
                  r"\bdow\b", r"\bcme\b", r"\bindex futures\b", r"\bshares?\b", r"\bu\.?s\.?\b"]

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
COST_PATTERNS = [r"transaction costs?", r"trading costs?", r"\bcommissions?\b", r"(?<!such )\bslippage\b",
                 r"bid[- ]ask", r"net of (fees|costs)", r"after (transaction |trading )?costs", r"market impact",
                 r"costs? of \d", r"\d+\s*(bps|basis points) (per|round|one-way)"]
CAPACITY_PATTERNS = [r"(?<!debt )(?<!types and )\bcapacity\b", r"(?<!olatility of )\bliquidity\b", r"\bliquid\b",
                     r"market impact", r"\bscalab"]
DATA_PUBLIC_PATTERNS = [r"(data|dataset|database|series|returns|prices|code)\b[^.]{0,40}\b(publicly|freely) available",
                        r"publicly available (data|dataset|database|sources?|from|at|on)\b", r"open data", r"freely (available|downloadable)",
                        r"yahoo finance", r"kenneth french", r"\bfred\b", r"common crawl"]


# Factor models a paper adjusts returns for (most specific first). Raw Sharpe ratios can be repackaged factor
# exposure; alpha after these models is the orthogonal part of the return.
FACTOR_MODELS: list[tuple[str, str]] = [
    ("q-factor model", r"\bq-?factor model|\bq5 model|hou,? xue,? and zhang"),
    ("Fama-French 6", r"\bsix-factor model|\b6-factor model|fama[- ]french six"),
    ("Fama-French 5", r"\bfive-factor model|\b5-factor model|fama[- ]french five|\bff5\b"),
    ("Carhart 4", r"\bcarhart\b|\bfour-factor model|\b4-factor model"),
    ("Fama-French 3", r"\bthree-factor model|\b3-factor model|fama[- ]french (?:model|factors?|three)"),
    ("CAPM", r"\bcapm\b|capital asset pricing model|jensen'?s alpha|market[- ]model alpha"),
    ("factor-adjusted", r"factor[- ]adjusted|risk[- ]adjusted alphas?|alphas? (?:relative|with respect) to (?:the )?"
                        r"(?:market|factors?)|spanning (?:test|regression)|after controlling for (?:known |common )?"
                        r"(?:risk )?factors"),
]


# Foundations: classic, market-independent theory kept regardless of region or era (e.g. the Soviet school of
# probability and control, whose results underpin optimal stopping, filtering and stochastic control in trading).
FOUNDATION_AUTHORS = [r"\bkolmogorov\b", r"\bshiryaev\b", r"\bshiryayev\b", r"\bstratonovich\b",
                      r"\bpontryagin\b", r"\blyapunov\b", r"\bkhinchin\b", r"\bkhintchine\b", r"\bkantorovich\b",
                      r"\bchebyshev\b", r"\bmarkov\b", r"\bgnedenko\b", r"\bdynkin\b", r"\bskorokhod\b",
                      r"\bgirsanov\b", r"\bliptser\b", r"\bkabanov\b", r"\bkrylov\b"]
FOUNDATION_TOPICS = [r"optimal stopping", r"quickest (change[- ]point )?detection", r"disorder problem",
                     r"sequential (analysis|testing)", r"stochastic (filtering|control)", r"nonlinear filtering",
                     r"maximum principle", r"change[- ]point detection"]

# --- Finance-subject gate -----------------------------------------------------------------------
# OpenAlex keyword and affiliation searches also return papers from other fields that share a word with
# finance ("factor zoo" -> zoo biology, "delisting" -> gene deletion, "quickest detection" -> radar).
# A paper stays only if its journal, its title or its stored abstract shows a finance subject.
# arXiv papers come from q-fin listings and pass automatically; pre-2000 foundations are kept earlier.
FINANCE_VENUE_TERMS = [
    r"financ", r"econom", r"portfolio", r"invest", r"futures", r"trading", r"\brisk\b", r"asset",
    r"banking", r"\bmoney\b", r"monetary", r"accounting", r"quantitative finance", r"derivatives",
    r"wealth", r"journal of business", r"management science", r"actuar", r"insurance", r"commodit",
    r"\bmarkets?\b", r"\bfintech", r"index investing", r"behavioral finance", r"credit", r"capital",
    r"fixed income",
]
FINANCE_TITLE_TERMS = [
    r"\bstocks?\b", r"\bequit", r"\breturns?\b", r"portfolio", r"\btrad(e|es|ing|er|ers)\b", r"\bmarkets?\b",
    r"\bassets?\b", r"\bpric(e|es|ing)\b", r"volatil", r"\bfunds?\b", r"invest", r"financ", r"futures",
    r"\boptions?\b", r"\bbonds?\b", r"\bcredit\b", r"hedg", r"\bfactors?\b", r"momentum", r"arbitrage",
    r"liquidity", r"\balpha\b", r"\bbeta\b", r"sharpe", r"\betfs?\b", r"\bcapital\b", r"earnings",
    r"\byields?\b", r"anomal", r"\bbanks?\b", r"econom", r"monetary", r"inflation", r"interest rate",
    r"dividend", r"valuation", r"crypto", r"bitcoin", r"commodit", r"currenc", r"order ?book",
    r"limit order", r"metaorder", r"market impact", r"\bspreads?\b", r"wealth", r"pension", r"leverag",
    r"drawdown", r"backtest", r"\bquant", r"cross[- ]section", r"\bfirms?\b", r"corporate", r"analyst",
    r"\bipos?\b", r"merger", r"sentiment", r"recession", r"\bforex\b", r"\bfx\b", r"\bcarry\b", r"\bvix\b",
    r"s&p", r"nasdaq", r"\bsectors?\b", r"\besg\b", r"premi(um|a)", r"\bvalue\b", r"\btrend", r"reversal",
    r"rebalanc", r"markowitz", r"black[- ]litterman", r"efficient frontier", r"mean[- ]variance",
    r"track records?", r"\bpnl\b", r"p&l", r"\bsignals?\b", r"protective puts?", r"stress test",
    r"covariance", r"correlation matri", r"robo[- ]advis", r"\bdefi\b", r"fintech", r"buffett",
    r"turn[- ]of[- ]the[- ]month", r"seasonalit", r"\badr\b", r"diversif", r"cointegration", r"\bvpin\b",
    r"transaction costs?", r"shorting", r"long[- ]short", r"short[- ]selling", r"investor", r"household",
    r"borrow", r"\bdebt\b", r"\bloans?\b", r"mortgage", r"insur", r"\btax", r"\bwage", r"startup",
    r"venture", r"\bboards?\b", r"activis", r"poison pill", r"r&d", r"alternatives", r"quotes",
    r"flows?\b", r"deleverag", r"selection bias", r"overfitting", r"data[- ]snooping", r"multiple testing",
    r"earning", r"exchange rate", r"index(ation| tracking| funds?)", r"value[- ]at[- ]risk", r"\bvar\b",
    r"fixed income", r"purged", r"\bmacro", r"out[- ]of[- ]sample", r"bankrupt", r"executive compensation",
    r"\bceos?\b", r"regime[- ]switching", r"fineco", r"correlation structure",
]
