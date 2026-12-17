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
