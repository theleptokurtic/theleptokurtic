"""Rebuild tests/fixtures/oxfordstrat_resources_2026-12-16.html from the listing as read on 2026-12-16.

Rows are (link text, slug path, rating). Rating None = the site shows no rating for that row.
The HTML mirrors the live page's table structure so the real parser is exercised.
"""
from pathlib import Path

B = "https://oxfordstrat.com/"
S = [
 ("2-Bar Narrow Range Pattern (Test: Exits)", "ideas/toby-crabel-narrow-range-1/", "C"),
 ("2-Bar Narrow Range Pattern (Test: Setup &amp; Exit)", "trading-strategies/toby-crabel-narrow-range-2/", "C"),
 ("3-Bar Momentum Pattern (Test: Filter &amp; Exit)", "trading-strategies/3-bar-momentum-pattern/", "C"),
 ("Adaptive Moving Average (Test: Setup &amp; Filter)", "trading-strategies/adaptive-moving-average-1/", "C"),
 ("Adaptive Moving Average (Test: Setup)", "trading-strategies/adaptive-moving-average-2/", "C"),
 ("ADX Filter (Test: Filter Threshold &amp; Entry)", "trading-strategies/adx/", "D"),
 ("ADX Filter (Test: Filter Threshold &amp; Look Back)", "trading-strategies/average-directional-index/", "D"),
 ("Aroon Indicator Breakout (Test: Setup)", "trading-strategies/aroon-indicator-breakout-1/", "C"),
 ("Aroon Indicator Breakout (Test: Setup 1 &amp; Exit)", "trading-strategies/aroon-indicator-breakout-2/", "C"),
 ("Aroon Indicator Breakout (Test: Setup 2 &amp; Exit)", "trading-strategies/aroon-indicator-breakout-3/", "C"),
 ("Aroon Indicator Crossover (Test: Setup &amp; Exit)", "trading-strategies/aroon-indicator-crossover/", "D"),
 ("Bollinger Bands %b (Test: Setup)", "trading-strategies/bollinger-bands-reversal/", "D"),
 ("Bollinger Bands %b (Test: Setup &amp; Filter)", "trading-strategies/bollinger-bands-reversal-2/", "D"),
 ("Bollinger Bands – Momentum Model (Test: Setup)", "trading-strategies/bollinger-band/", "C"),
 ("Directional Movement (Test: Filter)", "trading-strategies/directional-movement/", "C"),
 ("Doji Pattern – Reversal (Test: Setup &amp; Filter)", "trading-strategies/doji-countertrend-1/", "D"),
 ("Doji Pattern – Reversal (Test: Filter &amp; Exit)", "trading-strategies/doji-countertrend-2/", "D"),
 ("Doji Pattern – Trend (Test: Setup &amp; Filter)", "trading-strategies/doji-trend-1/", "C"),
 ("Doji Pattern – Trend (Test: Filter &amp; Exit)", "trading-strategies/doji-trend-2/", "C"),
 ("Donchian Channel (Test: Entry &amp; Exit 1)", "trading-strategies/donchian-channel-1/", "C"),
 ("Donchian Channel (Test: Entry &amp; Exit 2)", "trading-strategies/donchian-channel-2/", "C"),
 ("Donchian Channels, Combined (Test: Entry &amp; Exit)", "trading-strategies/combined-donchian-channels/", "C"),
 ("Dow Theory – Multiple Time Frames (Test: Entry)", "trading-strategies/dow-theory-trend-2/", "C"),
 ("Dow Theory – Trend (Test: Entry &amp; Exit)", "trading-strategies/dow-theory-trend/", "C"),
 ("Dual Momentum &amp; Rate of Change (Entry)", "trading-strategies/dual-momentum-rate-of-change/", "C"),
 ("Dual Momentum &amp; Vortex Indicator (Entry)", "trading-strategies/dual-momentum-vortex-indicator/", "C"),
 ("Engulfing Candlestick – Bearish (Test: Exits)", "trading-strategies/pattern-bearish-engulfing/", "D"),
 ("Engulfing Candlestick – Bullish (Test: Exits)", "trading-strategies/pattern-bullish-engulfing/", "D"),
 ("Engulfing Candlestick Type A – Bullish (Test: Exits)", "trading-strategies/pattern-bullish-engulfing-a/", "D"),
 ("Engulfing Candlestick Type A – Bullish (Test: Filter &amp; Exit)", "trading-strategies/pattern-bullish-engulfing-b/", "D"),
 ("False Breakout (Test: Setup &amp; Exit 1)", "trading-strategies/false-breakout-1/", "C"),
 ("False Breakout (Test: Setup &amp; Exit 2)", "trading-strategies/false-breakout-2/", "C"),
 ("Fractal Adaptive Moving Average (Test: Setup)", "trading-strategies/fractal-adaptive-moving-average/", "C"),
 ("Friday Momentum (Test: Filter)", "trading-strategies/short-term-trading-friday-momentum/", "D"),
 ("Gap Pattern – Type A (Test: Filter &amp; Exit)", "trading-strategies/gap-pattern/", "B"),
 ("Gap Pattern – Type B (Test: Filter &amp; Exit)", "trading-strategies/gap-pattern-2/", "C"),
 ("Greatest Swing Value (Test: Exits)", "trading-strategies/greatest-swing-value/", "D"),
 ("Greatest Swing Value – Trend (Test: Filter &amp; Exit)", "trading-strategies/greatest-swing-value-trend/", "C"),
 ("Heikin-Ashi Technique (Test: Setup &amp; Exit)", "trading-strategies/heikin-ashi-1/", "C"),
 ("Heikin-Ashi Technique (Test: Setup &amp; Filter)", "trading-strategies/heikin-ashi-2/", "D"),
 ("Hikkake Pattern (Test: Filter &amp; Exit)", "trading-strategies/hikkake-pattern/", "C"),
 ("Hikkake Pattern, Modified (Test: Filter &amp; Exit)", "trading-strategies/modified-hikkake-pattern/", "C"),
 ("Hook Pattern (Test: Exits)", "trading-strategies/pattern-hook/", "D"),
 ("Hook Pattern – Bearish (Test: Exits)", "trading-strategies/pattern-bear-hook/", "D"),
 ("Hook Pattern – Bullish (Test: Exits)", "trading-strategies/pattern-bull-hook/", "D"),
 ("Hull Moving Average Filter (Test: Entry &amp; Exit)", "trading-strategies/hull-moving-average/", "C"),
 ("Keltner Channels – 2-Phase Model (Test: Setup)", "trading-strategies/keltner-channels/", "C"),
 ("Keltner Channels – 3-Phase Model (Test: Setup)", "trading-strategies/keltner-channels-2/", "C"),
 ("Linear Regression Slope (Test: Filter &amp; Entry)", "trading-strategies/linear-regression/", "C"),
 ("Linear Regression Slope – Normalized (Test: Entry)", "trading-strategies/normalized-linear-regression/", "C"),
 ("Long Equity Trading System (Test: Filter &amp; Exit)", "trading-strategies/long-equity-trading-system/", "C"),
 ("MACD: Part 1 (Test: Entry)", "trading-strategies/macd-part-1/", "C"),
 ("MACD: Part 2 (Test: Entry)", "trading-strategies/macd-part-2/", "D"),
 ("Multiple Time Frames (Test: Entry)", "trading-strategies/multiple-time-frames-1/", "C"),
 ("Narrow Range N-Day Pattern (Test: Setup)", "trading-strategies/narrow-range/", "C"),
 ("NR7 Pattern (Test: Setup &amp; Exit)", "trading-strategies/nr7/", "C"),
 ("“One Night Stand” Trading System (Test: Filter)", "trading-strategies/short-term-trading-friday-momentum/", "D"),
 ("Oops Pattern (Test: Exits)", "trading-strategies/oops-pattern/", "D"),
 ("Oops Pattern – Bearish (Test: Exits)", "trading-strategies/bear-oops-pattern/", "D"),
 ("Oops Pattern – Bullish (Test: Exits)", "trading-strategies/bull-oops-pattern/", "C"),
 ("Opening Range Breakout (Test: Exits)", "trading-strategies/opening-range-breakout/", "D"),
 ("Opening Range Breakout – Weekly Bars (Test: Entry)", "trading-strategies/opening-range-breakout-weekly/", "D"),
 ("ORBP Counter-Trend (Test: Filter &amp; Exit)", "trading-strategies/orbp-countertrend/", "D"),
 ("ORBP with Momentum Filter (Test: Filter &amp; Exit)", "trading-strategies/orbp-trend/", "C"),
 ("ORBP with Price Channel Filter (Test: Filter &amp; Exit)", "trading-strategies/orbp-with-price-channel-filter/", "C"),
 ("Pathfinder (Test: Filter)", "trading-strategies/intermarket-analysis-pathfinder/", "C"),
 ("Price Breakout with NR7 Pattern (Test: Setup &amp; Exit)", "trading-strategies/price-breakout-nr7/", "C"),
 ("Price Breakout with NR7 Pattern (Test: Setup &amp; Entry)", "trading-strategies/price-breakout-nr7-entry/", "C"),
 ("Price Momentum (Test: Benchmark)", "trading-strategies/price-momentum-model/", "C"),
 ("Profit-Taking – Perry Kaufman (Test Period 1)", "trading-strategies/profit-taking-1/", None),
 ("Profit-Taking – Perry Kaufman (Test Period 2)", "trading-strategies/profit-taking-2/", None),
 ("Relative Strength Index (RSI) Model (Test: Filter)", "trading-strategies/relative-strength-index-1/", "C"),
 ("Relative Strength Index (RSI) Model (Test: New Exits)", "trading-strategies/relative-strength-index-2/", "C"),
 ("Reversal Patterns: Part 1 (Test: Exits)", "trading-strategies/reversal-patterns-1/", "C"),
 ("Reversal Patterns: Part 2 (Test: Exits)", "trading-strategies/reversal-patterns-part-2/", "C"),
 ("Ross Hook Pattern (Test: Setup)", "trading-strategies/ross-hook-1/", "C"),
 ("Ross Hook Pattern with Filter (Test: Setup &amp; Filter)", "trading-strategies/ross-hook-filter-1/", "C"),
 ("Ross Hook Pattern with Filter (Test: Filter &amp; Exit 1)", "trading-strategies/ross-hook-filter-2/", "B"),
 ("Ross Hook Pattern with Filter (Test: Filter &amp; Exit 2)", "trading-strategies/ross-hook-filter-3/", "B"),
 ("Simple Moving Average Filter (Test: Entry &amp; Exit)", "trading-strategies/simple-moving-average/", "C"),
 ("Smash Day Pattern – Type A (Test: Filter &amp; Exit)", "trading-strategies/smash-day-pattern-a1/", "C"),
 ("Smash Day Pattern – Type A (Test: Exits)", "trading-strategies/smash-day-pattern-a2/", "C"),
 ("Smash Day Pattern – Type B (Test: Filter &amp; Exit)", "trading-strategies/smash-day-pattern-b1/", "B"),
 ("Smash Day Pattern – Type B (Test: Exits)", "trading-strategies/smash-day-pattern-b2/", "B"),
 ("Smash Day Pattern – Type C (Test: Exits)", "trading-strategies/smash-day-pattern-c/", "D"),
 ("TD Sequential (Test: Setup &amp; Countdown)", "trading-strategies/td-sequential-1/", None),
 ("The Livermore System: Part 1 (Test: Filters)", "trading-strategies/livermore-system-1/", "C"),
 ("The Livermore System: Part 2 (Test: Filters)", "trading-strategies/livermore-system-2/", "C"),
 ("Turtle Soup (Test: Setup &amp; Exit 1)", "trading-strategies/turtle-soup-plus-1/", "D"),
 ("Turtle Soup (Test: Setup &amp; Exit 2)", "trading-strategies/turtle-soup-plus-2/", "D"),
 ("Volatility Squeeze (Test: Filter)", "trading-strategies/volatility-squeeze/", "C"),
 ("Volume Filters: Part 1 (Test: Entry &amp; Exit)", "trading-strategies/volume-filters-1/", "C"),
 ("Volume Filters: Part 2 (Test: Entry &amp; Exit)", "trading-strategies/volume-filters-2/", "C"),
 ("Volume Filters: Part 3 (Test: Entry &amp; Exit)", "trading-strategies/volume-filters-3/", "C"),
 ("Vortex Indicator (Test: Entry)", "trading-strategies/vortex-indicator-1/", "C"),
 ("Wide Range N-Day Pattern (Test: Setup)", "trading-strategies/wide-range-pattern/", "D"),
 ("Wilder, Welles, Jr. – Volatility Breakout (Test: Entry)", "trading-strategies/welles-wilder-1/", "C"),
 ("Wyckoff, Richard – Mean Reversion (Test: Entry)", "trading-strategies/richard-wyckoff-mean-reversion-1/", "C"),
 ("Wyckoff, Richard – Mean Reversion (Test: Risk-Reward)", "trading-strategies/richard-wyckoff-mean-reversion-2/", "C"),
 ("Wyckoff, Richard – Mean Reversion (Test: Time Exits)", "trading-strategies/richard-wyckoff-mean-reversion-3/", "C"),
 ("Zero Lag Moving Average Filter (Test: Entry &amp; Exit)", "trading-strategies/zero-lag-moving-average/", "C"),
 ("Zero Lag Moving Average Filter (Test: Entry &amp; Filter)", "trading-strategies/zero-lag-moving-average-2/", "C"),
]
I = [
 ("TD Sequential – Adjusted (Test: Countdown &amp; Exit)", "indicators/td-sequential-3/"),
 ("TD Setup – Trend (Test: Setup &amp; Exit)", "indicators/td-setup-trend/"),
 ("TD Sequential (Test: Countdown &amp; Exit)", "indicators/td-sequential-2/"),
]
D = [
 ("Global Market Correlations: 1995-2014", "data/global-market-correlations/"),
 ("Volatility Clustering: Part 1", "data/volatility-clustering-1/"),
 ("Volatility Clustering: Part 2", "data/volatility-clustering-2/"),
 ("Volatility Clustering: Part 3", "data/volatility-clustering-3/"),
]

def rating_html(r):
    return "/".join(f"<strong>{g}</strong>" if g == r else g for g in "ABCD")

rows = ['<table><tbody><tr><td><strong>REVIEWS OF TRADING STRATEGIES (PUBLIC DOMAIN)</strong></td></tr>']
for text, path, r in S:
    tail = f" | Rating: {rating_html(r)}" if r else ""
    rows.append(f'<tr><td><a href="{B}{path}">{text}</a>{tail}</td></tr>')
rows.append('</tbody></table><table><tbody><tr><td><strong>REVIEWS OF TRADING INDICATORS (PUBLIC DOMAIN)</strong></td></tr>')
rows += [f'<tr><td><a href="{B}{p}">{t}</a></td></tr>' for t, p in I]
rows.append('</tbody></table><table><tbody><tr><td><strong>DATA ANALYSIS</strong></td></tr>')
rows += [f'<tr><td><a href="{B}{p}">{t}</a></td></tr>' for t, p in D]
rows.append('</tbody></table>')
html = ("<!-- Reconstructed from https://oxfordstrat.com/resources/ as read on 2026-12-16 (titles, links and "
        "ratings only). Copyright © Oxford Capital Strategies Ltd. All rights reserved. -->\n"
        "<html><body><article>\n" + "\n".join(rows) + "\n</article></body></html>\n")
out = Path(__file__).resolve().parents[1] / "tests/fixtures/oxfordstrat_resources_2026-12-16.html"
out.write_text(html, encoding="utf-8")
print(out, len(S), "strategies")
