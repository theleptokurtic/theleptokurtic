# Methodology (rubric v1.0)

The full, rendered version is at https://theleptokurtic.com/methodology.html and in
`leptokurtic/site/templates/methodology.html`. The scoring code in `leptokurtic/score.py` is the
authoritative definition. Summary:

| Component | Max | Basis |
|---|---|---|
| Evidence strength | 25 | t ≥ 3 (Harvey, Liu & Zhu 2016); implied t = Sharpe × √years when no t-stat is given |
| Sample length | 20 | ≥ 20y: 20, ≥ 10y: 14, ≥ 5y: 8, shorter: 3 (Lo 2002) |
| Validation | 20 | walk-forward 12 or out-of-sample 8; multiple-testing control +8 (Bailey & López de Prado 2014; White 2000) |
| Implementability | 15 | costs 10, capacity 5 (Novy-Marx & Velikov 2016) |
| Transparency | 10 | code 6, public data 4 |
| Peer review | 10 | ABDC A* 10, A 9, journal 6, preprint later published 5, preprint 2 |
| Penalties | | flexible model on < 10y or unstated sample: −10; simulation only: −15 |

Grades: A ≥ 70, B ≥ 55, C ≥ 40, D ≥ 25, E < 25. Unknown facts score zero, and `coverage` reports the share of
the checklist that could be verified. Grades are shown as *provisional* when coverage is below 50%.

The verdict rule for replications (`leptokurtic/replicate.py`): APPROVE if OOS Sharpe > 0.5, max drawdown > −25%,
walk-forward efficiency > 0.5, Monte Carlo p < 0.05 and no critical flags. REJECT if OOS Sharpe < 0, drawdown
< −40%, WFE < 0.3, p > 0.10, look-ahead detected or critical flags. Otherwise CONDITIONAL.

Since 22 December 2026 (after an independent code audit), a strategy re-tested by our own harness also needs all
of the following for APPROVE; missing any one gives CONDITIONAL, never REJECT on its own:
the permutation test p < 0.05 (its timing beats random timing with the same time in the market), an
out-of-sample Sharpe above buy-and-hold of the same instrument over the same test period, PBO ≤ 50%,
deflated Sharpe ≥ 0.95, and an out-of-sample Sharpe at least half the in-sample one. These stop plain market
exposure or a lucky parameter choice from being approved as the paper's edge. A strategy that loses money on
average in its walk-forward training windows is REJECTED (walk-forward efficiency is undefined there).

**How AI-written code is tested** (`leptokurtic/lockbox.py`, since 24 December 2026). The code is written in one
job and run in another that holds no keys. Each strategy runs in its own container with no network, read-only
files, no privileges, and limits on memory, time and output. A third job checks the shape of every result,
works out the verdict again from the measurements, and puts the code and results on a branch. A person reads the
code before it is merged; nothing is published until then. Software versions are locked and shown with the
verdict. If the code changes after its test, its verdict is not used until it is tested again. One limit remains:
code shares a process with the harness that measures it, which is why it is read before merging.

Costs: 10 bps commission per unit traded, half of a 5 bps quoted spread on each trade (so a round trip pays the
full spread), a random slippage averaging 2 bps, and square-root market impact (capped at 100% participation;
a day with no volume is charged the cap). A signal uses data up to a bar's close and the trade is assumed to fill at
that same close, a common but slightly optimistic convention; filling at the next open is a planned option.
