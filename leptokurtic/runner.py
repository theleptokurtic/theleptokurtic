"""Run the validation harness on implemented strategies and store the verdicts on their cards.

A verdict is only issued for a *real implementation of the paper's rules*:
  * strategies/generated/<card-id>.py  (one class subclassing BaseSignalGenerator, reviewed before commit), or
  * a verified example registered in notebooks.EXAMPLES.
Family starter templates never produce verdicts: testing a template is not testing the paper.
"""

from __future__ import annotations

import importlib.util
import inspect
import os
from datetime import date
from pathlib import Path

from leptokurtic.catalog import Catalog
from leptokurtic.notebooks import REPO_ROOT
from leptokurtic.strategy_base import BaseSignalGenerator

GENERATED = REPO_ROOT / "strategies" / "generated"


def load_strategy_class(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    classes = [c for _, c in inspect.getmembers(mod, inspect.isclass)
               if issubclass(c, BaseSignalGenerator) and c is not BaseSignalGenerator and c.__module__ == mod.__name__]
    if len(classes) != 1:
        raise ValueError(f"{path.name}: expected exactly one strategy class, found {len(classes)}")
    return classes[0]


def implemented(card_ids: set[str]) -> dict[str, tuple[Path, str]]:
    """card id -> (strategy file, implementation label)."""
    found = {}
    # SECURITY (audit F1): AI-written files are executed in-process, so they run only where explicitly allowed
    # (a job with no secrets and no push rights). Hand-written strategies under strategies/ are unaffected.
    generated = sorted(GENERATED.glob("*.py")) if os.getenv("LEPTO_ALLOW_UNSANDBOXED_CODEGEN") == "1" else []
    for f in generated:
        cid = f.stem if f.stem in card_ids else f.stem.replace("_", "-")
        if cid in card_ids:
            found[cid] = (f, "implementation of the paper's rules (generated, checked)")
    return found


def adjusted_bars(prov, ticker: str = "SPY"):
    """Daily bars with the dividend/split adjustment applied to all prices.

    Days with a missing price are removed, never filled in, and listed in df.attrs["dropped"]. Free data often has
    one, for example an unfinished row for today. More than a handful means the download is broken, so stop.
    """
    raw = prov.daily_bars(ticker, date(2000, 1, 1), date.today())
    ratio = raw["adj_close"] / raw["close"]
    df = raw[["open", "high", "low", "close", "volume"]].copy()
    for c in ("open", "high", "low", "close"):
        df[c] = df[c] * ratio
    bad = df[["open", "high", "low", "close"]].isna().any(axis=1)
    if bad.sum() > max(5, len(df) // 1000):
        raise ValueError(f"{ticker}: {int(bad.sum())} days have missing prices; the download looks broken, try again")
    dropped = [str(d.date()) for d in df.index[bad]]
    df = df[~bad].copy()
    df.attrs["dropped"] = dropped
    return df


def compute(cls, df, factors=None, n_sims: int = 1000, universe: str = "") -> dict:
    """Run the harness on one strategy class. Touches no files, network or cards."""
    from leptokurtic.factors import factor_regression
    from leptokurtic.validation import strategy_returns, validate

    rep = validate(cls, df, universe=universe, n_sims=n_sims)
    if any("almost never invested" in f for f in rep.red_flags):
        return {"status": "implementation_failed"}
    if factors is None:
        ortho = {"error": "factor data unavailable"}
    else:
        try:                                       # factor data is optional for the verdict
            ortho = factor_regression(strategy_returns(cls(), df)[0], factors)
        except Exception as e:
            ortho = {"error": f"{type(e).__name__}"}
    out = rep.result.model_dump(mode="json")
    out.update({
        "split": rep.split,
        "walk_forward": {k: v for k, v in rep.walk_forward.items() if k != "param_cv"},
        "bootstrap": {k: v for k, v in rep.bootstrap.items() if k != "distribution"},
        "permutation": rep.permutation, "pbo_detail": rep.pbo, "dsr_detail": rep.dsr,
        "reality_check": rep.reality_check, "red_flags": rep.red_flags,
        "orthogonality": {k: v for k, v in ortho.items() if k not in ("start", "end")},
    })
    return out


def run_card(cat: Catalog, card_id: str, path: Path, label: str, ticker: str = "SPY", n_sims: int = 1000,
             provider: str | None = None) -> dict:
    from leptokurtic.data.providers import get_provider
    from leptokurtic.factors import load_french_factors

    card = next(c for c in cat.cards if c.id == card_id)
    cls = load_strategy_class(path)
    prov = get_provider(provider)
    df = adjusted_bars(prov, ticker)
    try:
        factors = load_french_factors()
    except Exception:
        factors = None
    out = compute(cls, df, factors, n_sims, universe=ticker)
    if out["status"] == "implementation_failed":
        # Code that barely trades says more about the code than the paper: no verdict, and the card says why.
        card.replication = {"status": "implementation_failed", "run_date": date.today().isoformat(),
                            "implementation": label, "strategy_file": str(path.relative_to(REPO_ROOT)),
                            "reason": "the generated code was invested on fewer than 2% of days, so it does not "
                                      "implement the paper's rules; no verdict was given"}
        cat.save_card(card)
        cat.event("code_rejected", card, detail="harness: almost never invested; no verdict")
        return {"id": card_id, "verdict": None, "status": "implementation_failed"}
    out.update({
        "implementation": label, "strategy_file": str(path.relative_to(REPO_ROOT)),
        "run_date": date.today().isoformat(),
        "data": {"provider": getattr(prov, "credit", prov.name), "ticker": ticker,
                 "survivorship_risk": not prov.point_in_time},
    })
    card.replication = out
    cat.save_card(card)
    cat.event("verdict", card, detail=f"{out['verdict']}; OOS Sharpe {out['oos_sharpe']:.2f}; "
                                      f"data {out['data']['provider']}")
    return {"id": card_id, "verdict": out["verdict"], "oos_sharpe": out["oos_sharpe"]}


def run_all(catalog_dir: str = "catalog", ticker: str = "SPY", limit: int = 20,
            provider: str | None = None) -> list[dict]:
    cat = Catalog(catalog_dir)
    todo = implemented({c.id for c in cat.cards})
    log = []
    # Audit F7: oldest result first (never-run first), so every strategy gets its turn when there are more
    # than `limit`; previously the first 20 alphabetically were re-run forever and the rest never.
    by_id = {c.id: c for c in cat.cards}
    def last_run(cid):
        r = by_id[cid].replication or {}
        return r.get("run_date") or ""
    order = sorted(todo, key=lambda cid: (last_run(cid), cid))
    for cid in order[:limit]:
        path, label = todo[cid]
        try:
            log.append(run_card(cat, cid, path, label, ticker, provider=provider))
        except Exception as e:                     # one broken strategy must not stop the others
            log.append({"id": cid, "error": f"{type(e).__name__}: {e}"[:200]})
    return log
