"""The locked test job (audit F1): AI-written code runs only where there is nothing to steal and nowhere to send it.

Three GitHub jobs, each with the least it needs (.github/workflows/locked-tests.yml):

  write    has the AI key, cannot push.    Asks for code and reads it as text. Never runs it.
  test     no keys, cannot push.           Downloads prices, then runs each strategy in its own container:
                                           no network, read-only, no privileges, no environment, one strategy each.
  propose  can push a branch, no AI key.   Never imports the code. Treats every result as hostile input:
                                           strict shape and size checks, and the verdict is worked out again here.

The branch becomes live only when a person has read the code and merged it. The nightly refresh then copies the
merged verdict files (catalog/verdicts/*.json) onto the cards, still without running any generated code.

What this does not solve: a strategy shares a process with the harness that measures it, so hostile code could
report false numbers about itself. That is why the code must be read before merging.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import re
import sys
from datetime import date
from pathlib import Path

SCHEMA = 1
VERDICTS = "verdicts"
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{2,120}")
KEY_RE = re.compile(r"[A-Za-z0-9 _.+\-]{1,60}")
MAX_BYTES = 200_000
# "WFE 0.21 < 0.3" is normal harness text; tags, code fences, links and control characters are not
MARKUP = re.compile(r"<\s*[a-z/!?]|[`{}\\\x00-\x1f\x7f]|https?:|javascript:", re.I)
LABEL = "implementation of the paper's rules (AI-written, tested in a locked container, reviewed before merging)"
PINNED = ("numpy", "pandas", "pydantic")


def _sha(path: Path) -> str:
    """Hash of the text with Unix line endings, so a Windows checkout gives the same answer."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def strategy_file(folder: str | Path, card_id: str) -> Path:
    return Path(folder) / f"{card_id.replace('-', '_')}.py"


# --- write job -------------------------------------------------------------------------------------
def write_batch(catalog_dir: str | Path, out_dir: str | Path, limit: int, card_id: str | None = None) -> list[dict]:
    """Ask the AI for code for up to `limit` new papers. Saves text files and attempts.json. Runs nothing."""
    from leptokurtic import codegen
    from leptokurtic.catalog import Catalog
    from leptokurtic.extract import llm

    if not llm.enabled():
        raise SystemExit("no AI key found: check the ANTHROPIC_API_KEY secret")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cat = Catalog(catalog_dir)
    if card_id:
        cards = [c for c in cat.cards if c.id == card_id]
        if not cards:
            raise KeyError(f"no card with id {card_id!r}")
    else:
        cards = codegen.candidates(cat, limit)
    log = []
    for c in cards:
        try:
            path, res = codegen.generate(c.model_dump(mode="json"), out_dir=out)
        except Exception as e:                           # provider hiccup: not recorded, so it is tried again
            print(f"  {c.id}: AI call failed ({type(e).__name__}: {str(e)[:150]})")
            continue
        if not path and codegen.TRUNCATED in res.errors:
            print(f"  {c.id}: reply cut off, will be tried again")
            continue
        detail = "saved" if path else "; ".join(res.errors)[:300]
        log.append({"id": c.id, "ok": bool(path), "detail": detail})
        print(f"  {c.id}: {detail}")
    if cards and not log:
        raise SystemExit("every AI call failed; nothing to test (see the messages above)")
    (out / "attempts.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    return log


# --- test job --------------------------------------------------------------------------------------
def fetch_inputs(out_dir: str | Path, ticker: str = "SPY", provider: str | None = None) -> dict:
    """Trusted code, with network: prices and factors to plain CSV, plus a manifest describing them."""
    from leptokurtic.data.providers import get_provider
    from leptokurtic.factors import load_french_factors
    from leptokurtic.runner import adjusted_bars

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    prov = get_provider(provider)
    df = adjusted_bars(prov, ticker)
    df.to_csv(out / "prices.csv", index_label="date")
    man = {"ticker": ticker, "provider": getattr(prov, "credit", prov.name),
           "survivorship_risk": not prov.point_in_time,
           "first": str(df.index[0].date()), "last": str(df.index[-1].date()), "rows": len(df),
           "prices_sha256": _sha(out / "prices.csv"), "factors": False}
    try:
        load_french_factors().to_csv(out / "factors.csv", index_label="date")
        man["factors"] = True
    except Exception as e:                               # optional for the verdict
        print(f"  factor data unavailable ({type(e).__name__}); verdicts will have no factor check")
    (out / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    return man


def run_one(strategy: str | Path, inputs: str | Path, n_sims: int = 1000) -> dict:
    """Inside the container: run the full harness on one strategy file. Returns plain numbers and text."""
    import importlib.metadata as md
    import platform

    import pandas as pd

    from leptokurtic.runner import compute, load_strategy_class

    inputs = Path(inputs)
    df = pd.read_csv(inputs / "prices.csv", index_col="date", parse_dates=True)
    fac = inputs / "factors.csv"
    factors = pd.read_csv(fac, index_col="date", parse_dates=True) if fac.exists() else None
    versions = {"python": platform.python_version(), **{p: md.version(p) for p in PINNED}}
    out = {"schema": SCHEMA, "code_sha256": _sha(Path(strategy)), "versions": versions}
    try:
        out["result"] = compute(load_strategy_class(Path(strategy)), df, factors, n_sims=n_sims)
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"[:200]
    return out


def run_one_to_stdout(strategy: str, inputs: str, n_sims: int = 1000) -> None:
    """Anything the strategy prints goes to stderr, so stdout holds one JSON document or the result is refused."""
    with contextlib.redirect_stdout(sys.stderr):
        res = run_one(strategy, inputs, n_sims)
    sys.stdout.write(json.dumps(_no_nan(res)))


def _no_nan(x):
    if isinstance(x, dict):
        return {str(k): _no_nan(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_no_nan(v) for v in x]
    if hasattr(x, "item"):                               # numpy scalar
        x = x.item()
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if x is None or isinstance(x, (bool, int, float, str)):
        return x
    return str(x)


# --- propose job -----------------------------------------------------------------------------------
class Refused(ValueError):
    """A result that does not look exactly as it should."""


def _clean(x, depth: int = 0):
    """Plain, finite, short and printable, or refused. Nothing that could carry markup reaches the site."""
    if depth > 5:
        raise Refused("nested too deeply")
    if x is None or isinstance(x, bool):
        return x
    if isinstance(x, (int, float)):
        if not math.isfinite(x) or abs(x) > 1e9:
            raise Refused("number out of range")
        return x
    if isinstance(x, str):
        if len(x) > 400 or MARKUP.search(x):
            raise Refused("text contains markup, a link or control characters, or is too long")
        return x
    if isinstance(x, list):
        if len(x) > 200:
            raise Refused("list too long")
        return [_clean(v, depth + 1) for v in x]
    if isinstance(x, dict):
        if len(x) > 80:
            raise Refused("too many fields")
        bad = [k for k in x if not isinstance(k, str) or not KEY_RE.fullmatch(k)]
        if bad:
            raise Refused("unexpected field name")
        return {k: _clean(v, depth + 1) for k, v in x.items()}
    raise Refused(f"unexpected type {type(x).__name__}")


DETAIL_KEYS = {"split", "walk_forward", "bootstrap", "permutation", "pbo_detail", "dsr_detail", "reality_check",
               "red_flags", "orthogonality"}
RANGES = {"oos_sharpe": (-20, 20), "is_sharpe": (-20, 20), "benchmark_oos_sharpe": (-20, 20), "max_drawdown": (-1, 0),
          "mc_p_value": (0, 1), "pbo": (0, 1), "deflated_sharpe": (0, 1), "permutation_p": (0, 1)}


def _details(r: dict) -> dict:
    """The supporting blocks, numbers only where the page prints numbers, so a wrong type cannot break the site."""
    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    def numeric(v):
        if isinstance(v, dict):
            return all(numeric(x) for x in v.values())
        if isinstance(v, list):
            return all(numeric(x) for x in v)
        return v is None or isinstance(v, bool) or num(v)

    d = {k: r[k] for k in DETAIL_KEYS if k in r}
    if not isinstance(d.get("split", ""), str):
        raise Refused("split should be text")
    flags = d.setdefault("red_flags", [])
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        raise Refused("red flags should be a list of text")
    for k in DETAIL_KEYS - {"split", "red_flags"}:
        block = d.setdefault(k, {})
        rest = {x: v for x, v in block.items() if x not in ("reading", "error")} if isinstance(block, dict) else "?"
        if not numeric(rest):
            raise Refused(f"{k} should hold numbers")
    for k, need in (("walk_forward", ["windows"]), ("bootstrap", ["ci_low", "ci_high"]), ("permutation", ["p_value"])):
        if not all(num(d[k].get(x)) for x in need):
            raise Refused(f"{k} is incomplete")
    o = d["orthogonality"]
    if not all(num(o.get(x)) for x in ("r2", "alpha_ann", "alpha_t")) or not isinstance(o.get("reading"), str):
        d["orthogonality"] = {"error": "factor check unavailable"}
    return d


def check_result(raw: bytes, code_sha256: str, manifest: dict) -> dict:
    """Hostile input -> the replication block for a card. The verdict is recomputed, never taken from the file."""
    from pydantic import ValidationError

    from leptokurtic.replicate import ReplicationResult, decide

    if len(raw) > MAX_BYTES:
        raise Refused("result file too large")
    try:
        d = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as e:
        raise Refused("not a JSON document (crashed, timed out, or printed over its result)") from e
    if not isinstance(d, dict) or set(d) - {"schema", "code_sha256", "versions", "result", "error"}:
        raise Refused("unexpected fields")
    if d.get("schema") != SCHEMA or d.get("code_sha256") != code_sha256:
        raise Refused("result belongs to a different file or version")
    versions = _clean(d.get("versions") or {})
    if set(versions) != {"python", *PINNED}:
        raise Refused("software versions missing")
    if d.get("error"):
        return {"status": "implementation_failed", "versions": versions,
                "reason": "the generated code stopped with an error, so there is no verdict"}
    r = _clean(d.get("result"))
    if not isinstance(r, dict):
        raise Refused("no result")
    if r.get("status") == "implementation_failed":
        return {"status": "implementation_failed", "versions": versions,
                "reason": "the generated code was invested on fewer than 2% of days, so it does not implement the "
                          "paper's rules; no verdict was given"}
    unknown = set(r) - set(ReplicationResult.model_fields) - DETAIL_KEYS
    if unknown:
        raise Refused(f"unexpected result fields: {len(unknown)}")
    try:
        res = ReplicationResult(**{k: v for k, v in r.items() if k in ReplicationResult.model_fields})
    except ValidationError as e:
        raise Refused("result fields have the wrong type") from e
    for k, (lo, hi) in RANGES.items():
        v = getattr(res, k)
        if v is not None and not lo <= v <= hi:
            raise Refused(f"{k} is impossible ({v})")
    if res.oos_sharpe is None or res.max_drawdown is None or res.mc_p_value is None:
        raise Refused("key measurements missing")
    res.status, res.monitoring = "replicated", []
    res.data_provider, res.universe = manifest["provider"], manifest["ticker"]
    res.verdict, res.verdict_reasons = decide(res)
    return {**res.model_dump(mode="json"), **_details(r), "versions": versions}


def propose(catalog_dir: str | Path, code_dir: str | Path, results_dir: str | Path,
            generated_dir: str | Path = "strategies/generated") -> str:
    """Check everything, write the code and verdict files for the branch, and return a summary (Markdown)."""
    from leptokurtic.catalog import Catalog
    from leptokurtic.codegen import attempted, record_attempt, static_check

    cat = {c.id: c for c in Catalog(catalog_dir).cards}
    code_dir, results_dir, gen = Path(code_dir), Path(results_dir), Path(generated_dir)
    man = _clean(json.loads((results_dir / "manifest.json").read_text(encoding="utf-8")))
    data = {k: man[k] for k in ("provider", "ticker", "survivorship_risk", "first", "last", "rows", "prices_sha256")}
    done = attempted(catalog_dir)
    rows, today = [], date.today().isoformat()
    for a in json.loads((code_dir / "attempts.json").read_text(encoding="utf-8")):
        cid = a["id"]
        if not ID_RE.fullmatch(cid) or cid not in cat:
            continue
        title = re.sub(r"[|\n<>\[\]`]", " ", cat[cid].paper.title)[:110]
        src = strategy_file(code_dir, cid)
        if not a["ok"] or not src.is_file():
            note, block = str(a["detail"])[:300], None
        else:
            text = src.read_text(encoding="utf-8")
            note, block = "", None
            if not static_check(text).ok:                 # checked before running too; text only, never imported
                note = "refused: fails the safety check"
            else:
                try:
                    f = results_dir / f"{src.stem}.json"
                    if f.is_symlink() or not f.is_file():
                        raise Refused("no result (timed out or crashed)")
                    block = check_result(f.read_bytes(), _sha(src), man)
                except Refused as e:
                    note = f"refused: {e}"
        if block:
            dest = strategy_file(gen, cid)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
            block.update({"run_date": today, "implementation": LABEL, "data": data, "code_sha256": _sha(dest),
                          "strategy_file": f"strategies/generated/{dest.name}"})
            vdir = Path(catalog_dir) / VERDICTS
            vdir.mkdir(parents=True, exist_ok=True)
            (vdir / f"{cid}.json").write_text(json.dumps(block, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        if cid not in done:
            record_attempt(catalog_dir, cid, bool(block), note or "tested in the locked job")
        rows.append((title, cid, block, re.sub(r"[|\n<>`]", " ", note)))
    return _summary(rows, data)


def _num(x, spec=".2f") -> str:
    return "–" if x is None else format(x, spec)


def _summary(rows: list, data: dict) -> str:
    out = [f"## Locked test results: {date.today().isoformat()}", "",
           f"Data: {data['ticker']} from {data['provider']}, {data['first']} to {data['last']}. "
           "Nothing is live until this branch is merged.", "",
           "| Paper | Verdict | Test Sharpe | Buy and hold | Max drawdown | p-value |", "|---|---|---|---|---|---|"]
    for title, _, b, note in rows:
        if b and b.get("verdict"):
            out.append(f"| {title} | **{b['verdict']}** | {_num(b['oos_sharpe'])} | "
                       f"{_num(b['benchmark_oos_sharpe'])} | "
                       f"{_num(b['max_drawdown'], '.0%')} | {_num(b['mc_p_value'], '.3f')} |")
        else:
            out.append(f"| {title} | no verdict | – | – | – | {note or b['reason']} |")
    if not rows:
        out.append("| No eligible papers this time | | | | | |")
    tested = [r for r in rows if r[2]]
    if tested:
        out += ["", "### Before you merge, for each strategy", "",
                "1. Do the entry and exit rules in the code match the paper?",
                "2. Is any rule invented, or any number not in the paper?",
                "3. Does anything look odd: code that does more than compute a signal?", "",
                "If in doubt, do not merge. Files: " + ", ".join(f"`{strategy_file('strategies/generated', r[1])}`"
                                                                 for r in tested)]
    return "\n".join(out) + "\n"


# --- nightly refresh -------------------------------------------------------------------------------
def fold_verdicts(catalog_dir: str | Path, generated_dir: str | Path | None = None) -> list[dict]:
    """Copy merged verdict files onto their cards. Runs no generated code. Skips a file whose code has changed."""
    from leptokurtic import runner
    from leptokurtic.catalog import Catalog

    gen = Path(generated_dir) if generated_dir else runner.GENERATED
    files = sorted((Path(catalog_dir) / VERDICTS).glob("*.json"))
    if not files:
        return []
    cat = Catalog(catalog_dir)
    cards, log = {c.id: c for c in cat.cards}, []
    for f in files:
        card = cards.get(f.stem)
        if card is None:
            continue
        block = json.loads(f.read_text(encoding="utf-8"))
        code = strategy_file(gen, f.stem)
        if not code.is_file() or _sha(code) != block["code_sha256"]:
            log.append({"id": f.stem, "skipped": "the code changed after it was tested; run the locked job again"})
            continue
        if card.replication == block:
            continue
        card.replication = block
        cat.save_card(card)
        if block.get("verdict"):
            cat.event("verdict", card, detail=f"{block['verdict']}; OOS Sharpe {block['oos_sharpe']:.2f}; "
                                              f"data {block['data']['provider']}; locked job")
        else:
            cat.event("code_rejected", card, detail=f"locked job: {block.get('reason', '')}"[:300])
        log.append({"id": f.stem, "verdict": block.get("verdict"), "status": block["status"]})
    return log
