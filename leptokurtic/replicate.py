"""Replication + verdict stage (chain links 4-5).

v0.1 ships the contract and the decision rule; v0.2 plugs in the validation harness
(walk-forward, block-bootstrap Monte Carlo, PBO) that produces the metrics.

The verdict rule is the institutional standard from the project's backtesting framework:

  APPROVE      if ALL: OOS Sharpe > 0.5, Max DD > -25%, WFE > 0.5, MC p < 0.05, no critical flags
  REJECT       if ANY: OOS Sharpe < 0, Max DD < -40%, WFE < 0.3, MC p > 0.10, look-ahead bias,
                       critical flags
  CONDITIONAL  otherwise
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Verdict = Literal["APPROVE", "CONDITIONAL", "REJECT"]


class ReplicationResult(BaseModel):
    status: Literal["replicated", "external", "failed", "not_attempted"] = "not_attempted"
    harness_version: str | None = None
    data_provider: str | None = None          # "yahoo" now; "polygon" / "databento" / "norgate" later
    universe: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    oos_sharpe: float | None = None
    is_sharpe: float | None = None
    max_drawdown: float | None = None         # negative fraction, e.g. -0.18
    walk_forward_efficiency: float | None = None
    mc_p_value: float | None = None
    pbo: float | None = None                  # probability of backtest overfitting
    deflated_sharpe: float | None = None
    permutation_p: float | None = None        # signal timing vs random timing with the same exposure
    benchmark_oos_sharpe: float | None = None  # buy-and-hold of the same instrument, same test period
    wfe_undefined_loss: bool = False          # walk-forward in-sample windows lost money on average
    look_ahead_detected: bool = False
    critical_flags: list[str] = Field(default_factory=list)
    verdict: Verdict | None = None
    verdict_reasons: list[str] = Field(default_factory=list)
    monitoring: list[dict] = Field(default_factory=list)   # quarterly re-runs: {"date", "oos_sharpe", ...}

    @property
    def degradation_ratio(self) -> float | None:
        if self.oos_sharpe is None or not self.is_sharpe:
            return None
        return self.oos_sharpe / self.is_sharpe


def decide(r: ReplicationResult) -> tuple[Verdict, list[str]]:
    """Apply the APPROVE / CONDITIONAL / REJECT rule. Missing metrics block APPROVE."""
    reject: list[str] = []
    if r.oos_sharpe is not None and r.oos_sharpe < 0:
        reject.append(f"negative OOS Sharpe ({r.oos_sharpe:.2f})")
    if r.max_drawdown is not None and r.max_drawdown < -0.40:
        reject.append(f"max drawdown {r.max_drawdown:.0%} worse than -40%")
    if r.walk_forward_efficiency is not None and r.walk_forward_efficiency < 0.3:
        reject.append(f"walk-forward efficiency {r.walk_forward_efficiency:.2f} < 0.3")
    if r.wfe_undefined_loss:
        reject.append("walk-forward: the strategy lost money on average even in its training windows")
    if r.mc_p_value is not None and r.mc_p_value > 0.10:
        reject.append(f"Monte Carlo p-value {r.mc_p_value:.3f} > 0.10")
    if r.look_ahead_detected:
        reject.append("look-ahead bias detected")
    if r.critical_flags:
        reject.append("critical flags: " + ", ".join(r.critical_flags))
    if reject:
        return "REJECT", reject

    checks = {
        "OOS Sharpe > 0.5": r.oos_sharpe is not None and r.oos_sharpe > 0.5,
        "Max DD > -25%": r.max_drawdown is not None and r.max_drawdown > -0.25,
        "WFE > 0.5": r.walk_forward_efficiency is not None and r.walk_forward_efficiency > 0.5,
        "MC p < 0.05": r.mc_p_value is not None and r.mc_p_value < 0.05,
    }
    if r.status == "replicated":
        # Audit F2 (2026-12-22): our own tests must also show the edge is the paper's signal, not market
        # exposure or a lucky parameter pick. Each of these, when not met, blocks APPROVE (never REJECT alone).
        checks.update({
            "permutation p < 0.05 (timing beats random timing)": r.permutation_p is not None and r.permutation_p < 0.05,
            "OOS Sharpe above buy-and-hold": (r.oos_sharpe is not None and r.benchmark_oos_sharpe is not None
                                              and r.oos_sharpe > r.benchmark_oos_sharpe),
            "PBO <= 50%": r.pbo is not None and r.pbo <= 0.5,
            "deflated Sharpe >= 0.95": r.deflated_sharpe is not None and r.deflated_sharpe >= 0.95,
            "OOS Sharpe >= half in-sample": r.degradation_ratio is None or r.degradation_ratio >= 0.5,
        })
    if all(checks.values()):
        return "APPROVE", [f"passes: {k}" for k in checks]
    missing = [k for k, ok in checks.items() if not ok]
    return "CONDITIONAL", [f"not met or not measured: {k}" for k in missing]
