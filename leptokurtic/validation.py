"""Validation harness: the evidence behind every APPROVE / CONDITIONAL / REJECT verdict.

Implements the project's institutional backtesting framework (Prompt 8.1):

  * cost model          commission 10 bps + half-spread 2.5 bps (5 bps spread) + square-root market impact
                        + 2 bps random slippage, all per unit of turnover
  * 60/20/20 split      strict temporal order, asserted, date ranges reported
  * walk-forward        train 252 bars, test 63 bars, step 21 bars; parameters re-chosen on each training
                        window; Walk-Forward Efficiency (WFE) = annualised OOS return / annualised IS return
                        (Pardo 2008); window win rate
  * Monte Carlo         circular block bootstrap (21-day blocks, 1000 runs): 95% CI for the Sharpe ratio and
                        a p-value against "no edge" (bootstrap of the de-meaned series)
  * permutation test    circular shifts of the position series against the returns: does the *timing* of the
                        signal matter, or would any equally-active position series do as well?
  * multiple testing    Probability of Backtest Overfitting via CSCV (Bailey, Borwein, López de Prado & Zhu 2017),
                        Deflated Sharpe Ratio (Bailey & López de Prado 2014), White's Reality Check (2000)
  * look-ahead check    truncation test: removing future bars must not change any past position

Everything is plain numpy/pandas (no scipy), so it runs the same in Colab, CI and on a laptop.
All randomness is seeded. Inputs are daily bars; annualisation uses 252.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from statistics import NormalDist

import numpy as np
import pandas as pd

from leptokurtic.replicate import ReplicationResult, decide

ANN = 252
HARNESS_VERSION = "1.0"
_N = NormalDist()


# ----------------------------------------------------------------------------- costs

@dataclass
class CostModel:
    """Per-unit-turnover cost in fractions of notional. Defaults follow Prompt 8.1."""
    commission_bps: float = 10.0
    spread_bps: float = 5.0            # full quoted spread; we pay half on each trade
    slippage_bps: float = 2.0          # random component, mean 2 bps
    impact_coef: float = 0.1           # sqrt-impact coefficient (× daily vol × sqrt(participation))
    aum: float = 1_000_000.0           # notional traded at |position| = 1, used for participation
    seed: int = 7

    def cost(self, df: pd.DataFrame, turnover: pd.Series) -> pd.Series:
        rng = np.random.default_rng(self.seed)
        fixed = (self.commission_bps + self.spread_bps / 2) / 1e4
        slip = rng.exponential(self.slippage_bps / 1e4, len(turnover)) if self.slippage_bps else 0.0
        impact = 0.0
        if "volume" in df.columns and self.impact_coef:
            adv = (df["close"] * df["volume"]).rolling(20, min_periods=5).mean().shift(1)   # known before trading
            vol = df["close"].pct_change(fill_method=None).rolling(20, min_periods=5).std().shift(1)
            no_liquidity = adv.notna() & (adv <= 0)     # audit F10: zero volume gave an infinite cost
            part = (self.aum * turnover / adv.where(adv > 0)).clip(lower=0, upper=1.0).fillna(0)
            part = part.mask(no_liquidity & (turnover > 0), 1.0)   # no volume: charge the capped maximum
            impact = (self.impact_coef * vol.fillna(0) * np.sqrt(part)).fillna(0)
        return turnover * (fixed + slip + impact)


def strategy_returns(strategy, df: pd.DataFrame, costs: CostModel | None = None) -> tuple[pd.Series, pd.Series]:
    """Net daily returns and the (already one-bar-lagged) position series."""
    pos = strategy.positions(df).astype(float)
    ret = df["close"].pct_change(fill_method=None).fillna(0)
    turnover = pos.diff().abs().fillna(pos.abs())
    gross = pos * ret
    net = gross - (costs or CostModel()).cost(df, turnover)
    return net, pos


# ----------------------------------------------------------------------------- statistics

def sharpe(r: pd.Series | np.ndarray) -> float:
    r = np.asarray(r, dtype=float)
    r = r[~np.isnan(r)]
    sd = r.std(ddof=1) if len(r) > 1 else 0.0
    return float(np.sqrt(ANN) * r.mean() / sd) if sd > 0 else float("nan")


def perf_stats(r: pd.Series) -> dict:
    r = r.dropna()
    if r.empty:
        return {}
    years = len(r) / ANN
    eq = (1 + r).cumprod()
    dd = eq / eq.cummax() - 1
    downside = r[r < 0].std(ddof=1)
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else float("nan")
    var95 = float(np.quantile(r, 0.05))
    return {
        "cagr": float(cagr), "volatility": float(r.std(ddof=1) * np.sqrt(ANN)), "sharpe": sharpe(r),
        "sortino": float(np.sqrt(ANN) * r.mean() / downside) if downside and downside > 0 else float("nan"),
        "max_drawdown": float(dd.min()),
        "calmar": float(cagr / abs(dd.min())) if dd.min() < 0 else float("nan"),
        "var_95": var95, "cvar_95": float(r[r <= var95].mean()), "hit_rate": float((r[r != 0] > 0).mean())
        if (r != 0).any() else float("nan"), "years": years,
    }


def ann_return(r: pd.Series) -> float:
    return float(r.mean() * ANN)


# ----------------------------------------------------------------------------- split

@dataclass
class Split:
    train: pd.Index
    validation: pd.Index
    test: pd.Index

    def describe(self) -> str:
        f = lambda ix: f"{ix[0].date()} → {ix[-1].date()} ({len(ix)} bars)"  # noqa: E731
        return f"train {f(self.train)} | validation {f(self.validation)} | test {f(self.test)}"


def temporal_split(index: pd.Index, train: float = 0.6, val: float = 0.2) -> Split:
    n = len(index)
    a, b = int(n * train), int(n * (train + val))
    s = Split(index[:a], index[a:b], index[b:])
    assert s.train[-1] < s.validation[0] < s.validation[-1] < s.test[0], "split must be strictly time-ordered"
    return s


# ----------------------------------------------------------------------------- parameter grids

def auto_grid(params: dict, max_variants: int = 27) -> list[dict]:
    """Small neighbourhood grid around the given parameters (×0.5, ×1, ×1.5), capped."""
    axes = []
    for k, v in params.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            axes.append([(k, v)])
            continue
        if v <= 0 or (isinstance(v, int) and v < 2):     # signs, offsets, flags (-1, 0, 1): keep exactly as given
            axes.append([(k, v)])
            continue
        vals = sorted({max(1, round(v * m)) if isinstance(v, int) else round(v * m, 4) for m in (0.5, 1, 1.5)})
        axes.append([(k, x) for x in vals])
    grid = [dict(c) for c in itertools.product(*axes)]
    if len(grid) > max_variants:            # keep the base point, then an even spread
        step = len(grid) / max_variants
        grid = [grid[int(i * step)] for i in range(max_variants)]
        if params not in grid:
            grid[0] = dict(params)
    return grid


def variant_returns(strategy_cls, df: pd.DataFrame, grid: list[dict], costs: CostModel | None = None) -> pd.DataFrame:
    cols = {}
    for i, p in enumerate(grid):
        try:
            cols[f"v{i}"] = strategy_returns(strategy_cls(**p), df, costs)[0]
        except Exception:                    # an invalid parameter combination is simply skipped
            continue
    return pd.DataFrame(cols)


# ----------------------------------------------------------------------------- walk-forward

def walk_forward(strategy_cls, df: pd.DataFrame, grid: list[dict], train: int = 252, test: int = 63,
                 step: int = 21, costs: CostModel | None = None) -> tuple[pd.DataFrame, pd.Series, dict]:
    """Rolling re-optimisation. Each window: pick the grid point with the best training Sharpe, then
    measure it on the next `test` bars. Returns (per-window table, stitched OOS returns, summary).

    Windows overlap when step < test, so the stitched OOS series uses only the first `step` bars of each
    test window (non-overlapping). Parameters are chosen on returns computed from the whole series, which is
    look-ahead-safe because every indicator only uses past bars (checked separately by the truncation test).
    """
    R = variant_returns(strategy_cls, df, grid, costs)
    if R.empty:
        raise ValueError("no valid parameter combination")
    rows, oos = [], []
    for start in range(0, len(R) - train - test + 1, step):
        tr, te = R.iloc[start:start + train], R.iloc[start + train:start + train + test]
        best = tr.apply(sharpe).idxmax() if tr.std().gt(0).any() else R.columns[0]
        rows.append({"train_start": tr.index[0].date(), "test_start": te.index[0].date(),
                     "test_end": te.index[-1].date(), "params": grid[int(str(best)[1:])],
                     "is_ann_return": ann_return(tr[best]), "oos_ann_return": ann_return(te[best]),
                     "is_sharpe": sharpe(tr[best]), "oos_sharpe": sharpe(te[best])})
        oos.append(te[best].iloc[:step])
    table = pd.DataFrame(rows)
    stitched = pd.concat(oos) if oos else pd.Series(dtype=float)
    if table.empty:
        return table, stitched, {"windows": 0}
    is_mean, oos_mean = table["is_ann_return"].mean(), table["oos_ann_return"].mean()
    wfe = oos_mean / is_mean if is_mean > 0 else float("nan")
    stab = {}
    for k in grid[0]:
        vals = [p[k] for p in table["params"] if isinstance(p.get(k), (int, float))]
        if vals and np.mean(vals):
            stab[k] = float(np.std(vals) / abs(np.mean(vals)))
    return table, stitched, {"windows": len(table), "wfe": float(wfe), "is_mean": float(is_mean),
                             "win_rate": float((table["oos_ann_return"] > 0).mean()),
                             "oos_sharpe_stitched": sharpe(stitched), "param_cv": stab}


# ----------------------------------------------------------------------------- Monte Carlo

def _block_indices(n: int, block: int, rng) -> np.ndarray:
    starts = rng.integers(0, n, size=math.ceil(n / block))
    return (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n


def block_bootstrap(r: pd.Series, block: int = 21, n_sims: int = 1000, seed: int = 11) -> dict:
    """Circular block bootstrap of daily returns: Sharpe 95% CI and p-value for H0: Sharpe <= 0."""
    x = r.dropna().to_numpy(dtype=float)
    if len(x) < 2 * block:
        return {}
    rng = np.random.default_rng(seed)
    obs = sharpe(x)
    centered = x - x.mean()
    sims, null = np.empty(n_sims), np.empty(n_sims)
    for i in range(n_sims):
        idx = _block_indices(len(x), block, rng)
        sims[i], null[i] = sharpe(x[idx]), sharpe(centered[idx])
    return {"sharpe": obs, "ci_low": float(np.nanpercentile(sims, 2.5)), "ci_high": float(np.nanpercentile(sims, 97.5)),
            "p_value": float((np.sum(null >= obs) + 1) / (n_sims + 1)), "distribution": sims}


def permutation_test(pos: pd.Series, ret: pd.Series, n_perm: int = 1000, seed: int = 13, min_shift: int = 21) -> dict:
    """Circularly shift the position series against the returns. Keeps how often and how long the
    strategy is invested, destroys its timing. p = share of shifted series with Sharpe >= the real one."""
    p, r = pos.to_numpy(dtype=float), ret.reindex(pos.index).fillna(0).to_numpy(dtype=float)
    n = len(p)
    if n < 4 * min_shift or not p.any():
        return {}
    rng = np.random.default_rng(seed)
    obs = sharpe(p * r)
    shifts = rng.integers(min_shift, n - min_shift, size=n_perm)
    perm = np.array([sharpe(np.roll(p, s) * r) for s in shifts])
    return {"sharpe": obs, "p_value": float((np.sum(perm >= obs) + 1) / (n_perm + 1)),
            "perm_mean": float(np.nanmean(perm))}


# ----------------------------------------------------------------------------- multiple testing

def pbo_cscv(R: pd.DataFrame, n_blocks: int = 16) -> dict:
    """Probability of Backtest Overfitting by Combinatorially Symmetric Cross-Validation.

    R: T x N daily returns of N strategy variants. The sample is cut into S blocks; for every way of
    choosing S/2 blocks as in-sample, the best in-sample variant's out-of-sample rank is recorded.
    PBO = share of splits where that variant lands in the bottom half out of sample (logit <= 0).
    """
    R = R.dropna(how="all").fillna(0)
    T, N = R.shape
    if N < 4 or T < n_blocks * 5:          # with only a handful of variants PBO carries little information
        return {}
    blocks = np.array_split(np.arange(T), n_blocks)
    X = R.to_numpy()
    s1 = np.array([X[b].sum(0) for b in blocks])               # per-block sums
    s2 = np.array([(X[b] ** 2).sum(0) for b in blocks])        # per-block sums of squares
    cnt = np.array([len(b) for b in blocks])[:, None]
    logits, degr = [], []
    for combo in itertools.combinations(range(n_blocks), n_blocks // 2):
        m = np.zeros(n_blocks, bool)
        m[list(combo)] = True

        def sr(mask):
            n = cnt[mask].sum()
            mu = s1[mask].sum(0) / n
            var = s2[mask].sum(0) / n - mu ** 2
            return np.where(var > 0, mu / np.sqrt(np.maximum(var, 1e-18)), 0.0)
        is_sr, oos_sr = sr(m), sr(~m)
        best = int(np.argmax(is_sr))
        rank = (oos_sr < oos_sr[best]).sum() + 0.5                 # 0.5 = mid-rank for itself
        w = rank / N
        logits.append(math.log(w / (1 - w)))
        degr.append((is_sr[best] * math.sqrt(ANN), oos_sr[best] * math.sqrt(ANN)))
    logits = np.array(logits)
    d = np.array(degr)
    slope = float(np.polyfit(d[:, 0], d[:, 1], 1)[0]) if len(d) > 2 and d[:, 0].std() > 0 else float("nan")
    return {"pbo": float((logits <= 0).mean()), "n_splits": len(logits), "n_variants": N,
            "degradation_slope": slope}


def deflated_sharpe(r: pd.Series, n_trials: int, trial_sharpes: list[float] | None = None) -> dict:
    """Bailey & López de Prado (2014): probability that the true Sharpe exceeds the best Sharpe one would
    expect from `n_trials` unskilled attempts, given skewness and kurtosis of the returns."""
    x = r.dropna().to_numpy(dtype=float)
    T = len(x)
    if T < 30 or n_trials < 1 or x.std() == 0:
        return {}
    sr = x.mean() / x.std(ddof=1)                                # per-period Sharpe
    z = (x - x.mean()) / x.std(ddof=0)
    skew, kurt = float((z ** 3).mean()), float((z ** 4).mean())
    if trial_sharpes and len(trial_sharpes) > 1:
        var_sr = float(np.var(np.array(trial_sharpes) / math.sqrt(ANN), ddof=1))
    else:
        var_sr = (1 - skew * sr + (kurt - 1) / 4 * sr ** 2) / (T - 1)
    gamma = 0.5772156649
    if n_trials > 1:
        sr0 = math.sqrt(max(var_sr, 0)) * ((1 - gamma) * _N.inv_cdf(1 - 1 / n_trials)
                                           + gamma * _N.inv_cdf(1 - 1 / (n_trials * math.e)))
    else:
        sr0 = 0.0
    denom = math.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr ** 2, 1e-12))
    dsr = _N.cdf((sr - sr0) * math.sqrt(T - 1) / denom)
    return {"dsr": float(dsr), "sr_benchmark_ann": float(sr0 * math.sqrt(ANN)), "skew": skew, "kurtosis": kurt}


def whites_reality_check(R: pd.DataFrame, block: int = 21, n_sims: int = 1000, seed: int = 17) -> dict:
    """White (2000): is the best variant's mean return better than zero after accounting for having
    searched over all N variants? Circular block bootstrap of the max of the centred means."""
    X = R.dropna(how="all").fillna(0).to_numpy()
    T, N = X.shape
    if N < 2 or T < 2 * block:
        return {}
    rng = np.random.default_rng(seed)
    means = X.mean(0)
    v = math.sqrt(T) * means.max()
    Xc = X - means
    stats_ = np.array([math.sqrt(T) * Xc[_block_indices(T, block, rng)].mean(0).max() for _ in range(n_sims)])
    return {"p_value": float((np.sum(stats_ >= v) + 1) / (n_sims + 1)), "n_variants": N}


# ----------------------------------------------------------------------------- look-ahead

def lookahead_check(strategy, df: pd.DataFrame, n_cuts: int = 40, seed: int = 5) -> list[str]:
    """Perturbation test for look-ahead bias.

    For several cut points k, keep bars 0..k-1 unchanged and replace bar k with scrambled prices. The
    position *held on* bar k is decided at the close of bar k-1 (the base class lags by one bar), so it,
    and every earlier position, must be identical to the unperturbed run. A strategy that peeks at bar
    k (e.g. shift(-1)) changes. Plain truncation cannot catch a one-bar peek, because the execution lag
    hides it; scrambling the next bar can.
    """
    full = strategy.positions(df).to_numpy()
    rng = np.random.default_rng(seed)
    lo = max(60, len(df) // 10)
    problems = []
    cuts = set(rng.integers(lo, len(df) - 1, size=n_cuts).tolist())
    # Audit F3: a peek that happens only on calendar boundaries (month-ends, Fridays) slips past random cuts,
    # so also test a sample of bars that END a month or a week, i.e. the bar before a boundary.
    idx = pd.DatetimeIndex(df.index)
    pos = np.arange(len(idx))
    for mask, n in ((idx.to_period("M") != idx.to_period("M").to_series().shift(-1).to_numpy(), 24),
                    (idx.to_period("W") != idx.to_period("W").to_series().shift(-1).to_numpy(), 12)):
        ends = pos[(mask) & (pos >= lo) & (pos < len(idx) - 1)]
        if len(ends):
            cuts |= set(rng.choice(ends, size=min(n, len(ends)), replace=False).tolist())
    # the scrambled bar is the one AFTER a boundary bar, so a strategy reading tomorrow at month-end changes
    cuts = {min(k + 1, len(df) - 2) for k in cuts} | cuts
    for k in sorted(cuts):
        d = df.iloc[:k + 1].copy()
        shock = float(rng.choice([0.6, 0.75, 1.3, 1.6]))
        for c in ("open", "high", "low", "close", "volume"):        # volume too (audit F3)
            if c in d.columns:
                d.iloc[-1, d.columns.get_loc(c)] = df[c].iloc[k] * shock
        part = strategy.positions(d).to_numpy()
        if not (part == full[:k + 1]).all():
            bad = int(np.argmax(part != full[:k + 1]))
            problems.append(f"position on {df.index[bad].date()} changes when only the price on "
                            f"{df.index[k].date()} is altered: the strategy uses future data")
            break
    return problems


# ----------------------------------------------------------------------------- orchestration

@dataclass
class ValidationReport:
    result: ReplicationResult
    split: str
    full: dict
    is_stats: dict
    oos_stats: dict
    walk_forward: dict
    wf_table: pd.DataFrame
    bootstrap: dict
    permutation: dict
    pbo: dict
    dsr: dict
    reality_check: dict
    red_flags: list[str] = field(default_factory=list)

    def text(self) -> str:
        r = self.result
        L = [f"VERDICT: {r.verdict}", *[f"  - {x}" for x in r.verdict_reasons], "",
             f"Data split: {self.split}",
             f"In-sample Sharpe {r.is_sharpe:.2f} | out-of-sample (test) Sharpe {r.oos_sharpe:.2f} | "
             f"max drawdown {r.max_drawdown:.1%}",
             f"Walk-forward: {self.walk_forward.get('windows', 0)} windows, WFE "
             f"{self.walk_forward.get('wfe', float('nan')):.2f} (target > 0.5), window win rate "
             f"{self.walk_forward.get('win_rate', float('nan')):.0%} (target > 50%)"]
        if self.bootstrap:
            L.append(f"Monte Carlo (21-day block bootstrap ×1000): Sharpe 95% CI [{self.bootstrap['ci_low']:.2f}, "
                     f"{self.bootstrap['ci_high']:.2f}], p-value vs no edge {self.bootstrap['p_value']:.3f}")
        if self.permutation:
            L.append(f"Permutation test (signal timing): p = {self.permutation['p_value']:.3f}")
        if self.pbo:
            L.append(f"Probability of backtest overfitting (CSCV, {self.pbo['n_variants']} variants): "
                     f"{self.pbo['pbo']:.0%}")
        if self.dsr:
            L.append(f"Deflated Sharpe ratio: {self.dsr['dsr']:.2f} (probability the edge is real after the search)")
        if self.reality_check:
            L.append(f"White's Reality Check p-value: {self.reality_check['p_value']:.3f}")
        if self.red_flags:
            L += ["", "RED FLAGS:", *[f"  ⚠ {f}" for f in self.red_flags]]
        return "\n".join(L)


def validate(strategy_cls, df: pd.DataFrame, params: dict | None = None, grid: list[dict] | None = None,
             costs: CostModel | None = None, data_provider: str = "yahoo", universe: str = "",
             n_sims: int = 1000) -> ValidationReport:
    """Run the full Prompt 8.1 battery on one strategy class and one instrument's daily bars."""
    costs = costs or CostModel()
    params = dict(params or getattr(strategy_cls, "params", {}) or {})
    grid = grid or auto_grid(params)
    strat = strategy_cls(**params)
    red: list[str] = []

    la = lookahead_check(strat, df)
    net, pos = strategy_returns(strat, df, costs)
    sp = temporal_split(net.index)
    is_r, oos_r = net.loc[sp.train], net.loc[sp.test]
    full, is_s, oos_s = perf_stats(net), perf_stats(is_r), perf_stats(oos_r)

    table, stitched, wf = walk_forward(strategy_cls, df, grid, costs=costs)
    boot = block_bootstrap(net, n_sims=n_sims)
    perm = permutation_test(pos, df["close"].pct_change(fill_method=None).fillna(0), n_perm=n_sims)
    R = variant_returns(strategy_cls, df, grid, costs)
    pbo = pbo_cscv(R) if R.shape[1] >= 2 else {}
    trial_sr = [sharpe(R[c]) for c in R.columns] if not R.empty else None
    dsr = deflated_sharpe(net, n_trials=max(R.shape[1], 1), trial_sharpes=trial_sr)
    rc = whites_reality_check(R, n_sims=n_sims) if R.shape[1] >= 2 else {}

    if (pos != 0).mean() < 0.02:
        red.append("strategy is almost never invested (<2% of days)")
    if full.get("years", 0) < 5:
        red.append(f"short history ({full.get('years', 0):.1f} years)")
    if is_s.get("sharpe", 0) > 0 and oos_s.get("sharpe", 0) < 0.5 * is_s["sharpe"]:
        red.append("out-of-sample Sharpe is less than half the in-sample Sharpe")
    if pbo.get("pbo", 0) > 0.5:
        red.append(f"PBO {pbo['pbo']:.0%}: the best in-sample setting usually disappoints out of sample")
    if perm and perm["p_value"] > 0.10:
        red.append("permutation test: signal timing adds nothing over random timing")
    critical = list(la)

    result = ReplicationResult(
        status="replicated", harness_version=HARNESS_VERSION, data_provider=data_provider, universe=universe,
        period_start=net.index[0].date(), period_end=net.index[-1].date(),
        oos_sharpe=oos_s.get("sharpe"), is_sharpe=is_s.get("sharpe"), max_drawdown=full.get("max_drawdown"),
        walk_forward_efficiency=wf.get("wfe") if wf.get("wfe") == wf.get("wfe") else None,
        wfe_undefined_loss=bool(wf.get("windows")) and wf.get("is_mean", 1.0) <= 0,
        permutation_p=perm.get("p_value") if perm else None,
        benchmark_oos_sharpe=perf_stats(df["close"].pct_change(fill_method=None).reindex(sp.test).fillna(0)).get("sharpe"),
        mc_p_value=boot.get("p_value"), pbo=pbo.get("pbo"), deflated_sharpe=dsr.get("dsr"),
        look_ahead_detected=bool(la), critical_flags=critical)
    verdict, reasons = decide(result)
    result.verdict, result.verdict_reasons = verdict, reasons
    return ValidationReport(result, sp.describe(), full, is_s, oos_s, wf, table, boot, perm, pbo, dsr, rc, red)
