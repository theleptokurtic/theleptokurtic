"""Orthogonality: how much of a strategy is just known factor exposure?

    r_s - r_f = alpha + sum_k beta_k F_k + e

The factor part is what cheap factor funds already deliver; alpha + e is the orthogonal part. We report
R^2 (share explained by factors), alpha (annualised) with a Newey-West t-statistic, the betas with their
t-statistics, the information ratio alpha / sd(e), and a one-line plain-English reading.

Factors: Fama-French 5 factors + momentum, daily, from Kenneth French's data library (free), or ETF
proxies (SPY, IWM, IWD-IWF, MTUM, QUAL, USMV) when the library is unreachable.
"""

from __future__ import annotations

import io
import urllib.request
import zipfile

import numpy as np
import pandas as pd

ANN = 252
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FF5 = FRENCH + "F-F_Research_Data_5_Factors_2x3_daily_CSV.zip"
MOM = FRENCH + "F-F_Momentum_Factor_daily_CSV.zip"
NAMES = {"Mkt-RF": "market", "SMB": "size", "HML": "value", "RMW": "profitability", "CMA": "investment",
         "Mom": "momentum", "SPY": "market", "IWM-SPY": "size", "IWD-IWF": "value", "MTUM-SPY": "momentum",
         "QUAL-SPY": "quality", "USMV-SPY": "low volatility"}


def _read_french(url: str) -> pd.DataFrame:
    req = urllib.request.Request(url, headers={"User-Agent": "theleptokurtic research (https://theleptokurtic.com)"})
    raw = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(req, timeout=60).read()))
    text = raw.read(raw.namelist()[0]).decode("latin-1").splitlines()
    start = next(i for i, ln in enumerate(text) if ln.strip()[:8].isdigit()) - 1
    rows = []
    for ln in text[start + 1:]:
        parts = [p.strip() for p in ln.split(",")]
        if not parts[0].isdigit() or len(parts[0]) != 8:
            break
        rows.append(parts)
    cols = [c.strip() for c in text[start].split(",")][1:]
    df = pd.DataFrame([r[1:] for r in rows], index=pd.to_datetime([r[0] for r in rows]), columns=cols).astype(float)
    return df / 100.0                                   # the library reports percent


def load_french_factors() -> pd.DataFrame:
    """Daily FF5 + momentum + risk-free rate, in decimal returns."""
    ff = _read_french(FF5)
    mom = _read_french(MOM)
    mom.columns = ["Mom"]
    return ff.join(mom, how="inner")


def etf_proxy_factors(load_daily) -> pd.DataFrame:
    """Long-short ETF proxies built with the notebook's `load_daily(ticker)` function. RF is set to 0."""
    px = {t: load_daily(t)["close"] for t in ("SPY", "IWM", "IWD", "IWF", "MTUM", "QUAL", "USMV")}
    r = pd.DataFrame(px).pct_change(fill_method=None).dropna()
    return pd.DataFrame({"SPY": r["SPY"], "IWM-SPY": r["IWM"] - r["SPY"], "IWD-IWF": r["IWD"] - r["IWF"],
                         "MTUM-SPY": r["MTUM"] - r["SPY"], "QUAL-SPY": r["QUAL"] - r["SPY"],
                         "USMV-SPY": r["USMV"] - r["SPY"], "RF": 0.0})


def newey_west_se(X: np.ndarray, resid: np.ndarray, lags: int | None = None) -> np.ndarray:
    """HAC standard errors (Bartlett kernel). X includes the constant column."""
    T = len(resid)
    lags = lags if lags is not None else int(np.floor(4 * (T / 100) ** (2 / 9)))
    XtX_inv = np.linalg.pinv(X.T @ X)
    u = X * resid[:, None]
    S = u.T @ u
    for lag in range(1, lags + 1):
        w = 1 - lag / (lags + 1)
        G = u[lag:].T @ u[:-lag]
        S += w * (G + G.T)
    return np.sqrt(np.diag(XtX_inv @ S @ XtX_inv))


def factor_regression(strategy_returns: pd.Series, factors: pd.DataFrame, min_obs: int = 252) -> dict:
    """Regress excess strategy returns on the factor columns (all except RF). Daily data."""
    fac = factors.copy()
    rf = fac.pop("RF") if "RF" in fac.columns else pd.Series(0.0, index=fac.index)
    data = pd.concat([strategy_returns.rename("s"), fac, rf.rename("RF")], axis=1, join="inner").dropna()
    if len(data) < min_obs:
        return {"error": f"only {len(data)} overlapping days with the factor data"}
    y = (data["s"] - data["RF"]).to_numpy()
    names = list(fac.columns)
    X = np.column_stack([np.ones(len(data)), data[names].to_numpy()])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    se = newey_west_se(X, resid)
    t = beta / np.where(se > 0, se, np.nan)
    r2 = 1 - resid.var() / y.var() if y.var() > 0 else float("nan")
    alpha_ann = beta[0] * ANN
    ir = beta[0] / resid.std(ddof=len(beta)) * np.sqrt(ANN) if resid.std() > 0 else float("nan")
    out = {"n_days": len(data), "start": data.index[0].date(), "end": data.index[-1].date(),
           "r2": float(r2), "alpha_ann": float(alpha_ann), "alpha_t": float(t[0]), "information_ratio": float(ir),
           "betas": {n: float(b) for n, b in zip(names, beta[1:], strict=True)},
           "beta_t": {n: float(x) for n, x in zip(names, t[1:], strict=True)}}
    out["reading"] = plain_reading(out)
    return out


def plain_reading(res: dict) -> str:
    r2, a, at = res["r2"], res["alpha_ann"], res["alpha_t"]
    big = [(n, b) for n, b in res["betas"].items() if abs(res["beta_t"].get(n, 0)) > 2 and abs(b) > 0.1]
    big.sort(key=lambda x: -abs(x[1]))
    expo = ", ".join(f"{NAMES.get(n, n)} ({b:+.2f})" for n, b in big[:3]) or "no large factor exposure"
    if r2 >= 0.6:
        lead = f"Mostly known factors: they explain {r2:.0%} of the daily variation ({expo})."
    elif r2 >= 0.3:
        lead = f"Partly known factors: {r2:.0%} of the variation is explained ({expo})."
    else:
        lead = f"Largely orthogonal: known factors explain only {r2:.0%} of the variation ({expo})."
    if at >= 3:
        tail = f" The alpha left after factors is {a:.1%} a year and clears the t > 3 bar (t = {at:.1f})."
    elif at >= 2:
        tail = f" The alpha left after factors is {a:.1%} a year (t = {at:.1f}): suggestive, below the t > 3 bar."
    else:
        tail = f" The alpha left after factors is {a:.1%} a year and not significant (t = {at:.1f})."
    return lead + tail
