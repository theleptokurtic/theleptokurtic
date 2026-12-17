from datetime import date

import pytest

from leptokurtic.extract.heuristic import extract, extract_sample, extract_sharpe
from leptokurtic.extract.llm import verify


@pytest.mark.parametrize("text,expected", [
    ("across 65 out-of-sample months (August 2020 to December 2025) demonstrates", (2020, 2025, 5)),
    ("S&P 500 constituents from year 2000 through year 2021. These", (2000, 2021, 21)),
    ("covering the period between 01/01/2015 and 28-08-2021. The result", (2015, 2021, 6)),
    ("from 03 January 2000 until 15 December 2014 we were", (2000, 2014, 14)),
    ("42 futures markets; 35 years (1980/01/01−2015/07/31)", (1980, 2015, 35)),
    ("over two decades of daily data", (None, None, 20)),
])
def test_sample_periods(text, expected):
    s, e, y = extract_sample(text, None)
    assert (s.value, e.value, y.value) == expected
    assert y.snippet                                            # every value carries its quote


def test_onwards_uses_publication_year():
    s, e, y = extract_sample("Quarterly data from WRDS datasets (2013 onwards) was used", date(2024, 12, 17))
    assert (s.value, e.value, y.value) == (2013, 2024, 11)


def test_sharpe_ignores_years_and_percentages():
    assert extract_sharpe("an annualized Sharpe ratio of 1.35 after costs").value == 1.35
    assert extract_sharpe("Sharpe ratio, number of trades and maximum drawdown in 2021").value is None


def test_seed_paper_facts(seed_papers):
    nco = extract(seed_papers["2611.05310"])
    assert nco.walk_forward.value and nco.out_of_sample.value
    assert nco.code_url.value == "https://github.com/obo-cloud/sp500-asymmetric-nco"
    assert not nco.transaction_costs.value          # "turnover and transaction drag" is not a cost model
    assert "regime_macro" in nco.families and "GICS sectors" in nco.instruments
    vix = extract(seed_papers["2103.02016"])
    assert "deep_learning" in vix.methods and vix.out_of_sample.value


def test_llm_values_must_be_quoted_verbatim():
    text = "We find a Sharpe ratio of 0.82 over 1990-2019 after transaction costs."
    assert verify(0.82, "a Sharpe ratio of 0.82 over", text)
    assert not verify(1.20, "a Sharpe ratio of 0.82 over", text)        # number not in quote
    assert not verify(0.82, "a Sharpe ratio of 0.82 in-sample", text)   # quote not in text
    assert verify(29, "over 1990-2019 after", text)                     # span of years
