"""Seven concept categories for glossary terms (taxonomy from the author's draft interactive book).

Priority: (1) the category the author gave the term in the draft, (2) keyword rules on the
term name, (3) keyword rules on the opening of the definition, (4) "general".
"""

from __future__ import annotations

import re

CATEGORIES = {
    "strategy": "Strategy",
    "risk": "Risk",
    "stats": "Statistics",
    "factor": "Factors",
    "market": "Markets",
    "tech": "Tech & execution",
    "general": "General",
}

# order matters: the first category whose pattern matches the TERM wins
TERM_RULES = [
    ("tech", r"anaconda|jupyter|notebook|\bconda\b|python|\bpip\b|library|package|dataframe|\bgui\b|\bide\b|github|\bsql\b|pandas|numpy|spyder|vs ?code|terminal|command|install|forward fill|\bffill\b|point[- ]in[- ]time"),
    ("general", r"fund of funds|private equity|hedge fund\b|redemption|lock[- ]up|gate\b|prime broker|limited partner|general partner|\bgdp\b|gross domestic|decentrali[sz]ed finance|\bdefi\b|ceteris paribus"),
    ("stats", r"variance ratio|likelihood ratio|information criterion|law of large numbers|central limit|shrinkage|lasso|ridge|elastic net|cross[- ]validation"),
    ("factor", r"\bfactors?\b|premium|anomal|smart beta|quality minus|minus (junk|weak|big|aggressive)|\bsmb\b|\bhml\b|\bumd\b|value (stocks|investing)|low[- ]vol(atility)? (anomaly|factor)|size effect|betting against beta"),
    ("risk", r"risk|drawdown|\bvar\b|value[- ]at[- ]risk|shortfall|leverage|exposure|hedg|stop[- ]loss|sizing|kelly|margin|tail|liquidation|ruin|ratio\b|sortino|calmar|omega|sharpe|treynor|volatility (target|scal)|high[- ]water|ulcer|position limit|deleverag|crash"),
    ("stats", r"regression|distribution|test\b|testing|statistic|correlat|covarian|bayes|markov|sampl|variance|kurtosis|skew|monte carlo|bootstrap|p-value|entropy|eigen|principal component|\bpca\b|garch|arch\b|arima|autocorrel|stationar|cointegrat|hurst|likelihood|estimat|copula|z-score|t-stat|confidence|overfit|bias\b|snooping|false (discovery|positive|negative)|type (i|ii) error|mean\b|median|standard deviation|model\b|filter\b|kalman|jump model|hidden state|simulation|null hypothesis|significance|degrees of freedom|geometric|arithmetic|logarithm|stochastic|brownian|random walk|deflated"),
    ("tech", r"algorithm|backtest|code|python|\bpip\b|\bapi\b|data(set|base| feed| quality| vendor)?\b|execution|order (book|type|flow)|\bvwap\b|\btwap\b|slippage|latency|high[- ]frequency|machine learning|neural|software|platform|indicator|\brsi\b|\bmacd\b|bollinger|moving average|oscillator|candlestick|chart|implementation shortfall|transaction cost|equity curve|walk[- ]forward|optimi[sz]ation|parameter|overlay|signal"),
    ("market", r"market|liquidity|contango|backwardation|futures curve|breadth|regime|bubble|yield|\betfs?\b|index|bull|bear|spread|volume|participation|advance|decline|sector|cycle|recession|inflation|money supply|central bank|fed\b|reserves|bond|treasury|credit|currency|commodit|vix|sentiment|divergence|correction|rally|capitulation|panic|turning point|efficien"),
    ("strategy", r"strateg|momentum|trend|arbitrage|pairs|allocation|portfolio|rotation|long[- ]short|market neutral|carry|mean reversion|contrarian|dual|absolute return|relative strength|130/30|core[- ]satellite|risk parity|rebalanc|trading (system|model|rule)|systematic|discretionary|event[- ]driven|global macro|swing|breakout|scalp"),
    ("general", r"fund\b|manager|fee|investor|allocator|track record|bias(es)?\b|behavio|herding|anchoring|aversion|prospect theory|psycholog|governance|continuity|compliance|regulat|due diligence|aum\b|prime broker"),
]
TEXT_RULES = [(c, p) for c, p in TERM_RULES if c != "general"]


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def classify(term: str, text: str, draft: dict[str, str]) -> str:
    key = _norm(term)
    if key in draft:
        return draft[key]
    base = _norm(re.sub(r"\([^)]*\)", "", term))      # "Hidden Markov Model (HMM)" -> "hidden markov model"
    if base in draft:
        return draft[base]
    t = term.lower()
    for cat, pat in TERM_RULES:
        if re.search(pat, t):
            return cat
    head = text[:260].lower()
    for cat, pat in TEXT_RULES:
        if re.search(pat, head):
            return cat
    return "general"


def load_draft(path) -> dict[str, str]:
    import json
    from pathlib import Path

    p = Path(path)
    if not p.exists():
        return {}
    cats = json.loads(p.read_text(encoding="utf-8")).get("categories", {})
    out = {}
    for term, cat in cats.items():
        out[_norm(term)] = cat
        out[_norm(re.sub(r"\([^)]*\)", "", term))] = cat
    return out
