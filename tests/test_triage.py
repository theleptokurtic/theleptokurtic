from leptokurtic.schema import Decision, Region
from leptokurtic.triage import triage


def test_real_seed_decisions(seed_papers):
    d = {k: triage(p) for k, p in seed_papers.items()}
    assert d["1912.04492"].decision == Decision.REJECT          # a book of 151 strategies
    assert d["2010.13036"].decision == Decision.REJECT          # Nikkei, agent-based simulation
    assert d["2508.16595"].decision == Decision.REJECT          # options / model-free hedging
    assert d["1908.02164"].decision == Decision.ACCEPT          # S&P 500 stat arb 2000-2021
    assert d["2611.05310"].decision == Decision.ACCEPT and d["2611.05310"].region == Region.US
    assert d["2207.10071"].region == Region.US_AND_INTL         # Dow/S&P and CSI 300
    assert d["2110.14914"].decision == Decision.REVIEW          # commodity futures, market not stated


def test_every_decision_has_a_reason(seed_papers):
    assert all(triage(p).reasons for p in seed_papers.values())
