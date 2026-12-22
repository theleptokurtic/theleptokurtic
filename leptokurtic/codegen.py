"""Paper -> code: generate a strategy implementation from a card, then gate it with static checks.

Chain position: between Scored and Replicated. Nothing generated here is trusted:
  1. The LLM writes a BaseSignalGenerator subclass from the card's facts (never from memory).
  2. `static_check` rejects code that can see the future or reach outside the sandbox:
       - shift() with a negative lag, rolling(..., center=True), negative iloc offsets
       - full-sample statistics (mean/std/quantile/... not on a rolling/expanding/ewm window)
       - imports beyond numpy/pandas/math/typing, and calls like open/exec/eval/__import__
  3. Code that passes is saved to strategies/generated/<card-id>.py with a provenance header
     and status UNVERIFIED. Only the validation harness (v0.2) can promote it to a verdict.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ALLOWED_IMPORTS = {"numpy", "pandas", "math", "typing", "dataclasses", "leptokurtic.strategy_base", "__future__"}
FORBIDDEN_CALLS = {"open", "exec", "eval", "compile", "__import__", "input", "globals", "locals", "setattr",
                   "getattr", "delattr", "breakpoint", "vars", "dir", "type", "object", "memoryview", "help",
                   "exit", "quit"}
# Audit F1: numpy / pandas reach files, the network and code evaluation through methods, not imports.
# Any attribute matching this is refused, whatever object it hangs off.
IO_ATTRS = re.compile(r"^(to_\w+|read_\w+|from_\w+|fromfile|tofile|load|loads|save|savez\w*|savetxt|loadtxt|"
                      r"genfromtxt|memmap|fromregex|frombuffer|DataSource|eval|query|pipe|system|popen|ctypes|"
                      r"ctypeslib|lib|testing|f2py|distutils|os|sys|io|builtins|compat|util|api|plotting|"
                      r"style|ExcelWriter|HDFStore|options|set_option)$")
# Audit F3: operations that look into later bars.
FUTURE_ATTRS = {"bfill", "backfill", "roll"}
FORBIDDEN_NAMES = {"os", "sys", "subprocess", "socket", "requests", "urllib", "shutil", "pathlib", "pickle"}
WINDOW_METHODS = {"rolling", "expanding", "ewm", "groupby", "resample"}
FULL_SAMPLE_STATS = {"mean", "std", "var", "median", "quantile", "max", "min", "sum", "rank", "zscore"}


@dataclass
class CheckResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _const_number(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _const_number(node.operand)
        return -v if v is not None else None
    return None


def _receiver_chain(node: ast.AST) -> list[str]:
    """Method names along a call chain: df['x'].rolling(5).mean() -> ['mean', 'rolling']."""
    names = []
    while isinstance(node, (ast.Call, ast.Attribute, ast.Subscript)):
        if isinstance(node, ast.Call):
            node = node.func
        elif isinstance(node, ast.Attribute):
            names.append(node.attr)
            node = node.value
        else:
            node = node.value
    return names


def _is_params_ref(node: ast.AST) -> bool:
    """self.params["k"] or p["k"] (with p = self.params), optionally wrapped in int()."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "int" and node.args:
        node = node.args[0]
    return isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and (
        (isinstance(node.value, ast.Attribute) and node.value.attr == "params")
        or (isinstance(node.value, ast.Name) and node.value.id in ("p", "params")))


def static_check(code: str) -> CheckResult:
    res = CheckResult()
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        res.errors.append(f"syntax error: {e}")
        return res
    has_subclass = False
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and any(
                (isinstance(b, ast.Name) and b.id == "BaseSignalGenerator") or
                (isinstance(b, ast.Attribute) and b.attr == "BaseSignalGenerator") for b in node.bases):
            has_subclass = True
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in {m.split(".")[0] for m in ALLOWED_IMPORTS}:
                    res.errors.append(f"line {node.lineno}: import of '{a.name}' is not allowed")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod not in ALLOWED_IMPORTS and mod.split(".")[0] not in {"numpy", "pandas", "math", "typing"}:
                res.errors.append(f"line {node.lineno}: import from '{mod}' is not allowed")
        elif isinstance(node, ast.Name) and (node.id in FORBIDDEN_NAMES or node.id.startswith("__")):
            res.errors.append(f"line {node.lineno}: use of '{node.id}' is not allowed")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__") and not (
                node.attr == "__init__" and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name) and node.value.func.id == "super"):
            res.errors.append(f"line {node.lineno}: dunder attribute '.{node.attr}' is not allowed")
        elif isinstance(node, ast.Attribute) and (IO_ATTRS.match(node.attr) or node.attr in FORBIDDEN_NAMES):
            res.errors.append(f"line {node.lineno}: '.{node.attr}' (file, network or code access) is not allowed")
        elif isinstance(node, ast.Attribute) and node.attr in FUTURE_ATTRS:
            res.errors.append(f"line {node.lineno}: '.{node.attr}' uses later bars")
        elif isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id in FORBIDDEN_CALLS:
                res.errors.append(f"line {node.lineno}: call to '{f.id}' is not allowed")
            if isinstance(f, ast.Attribute):
                if f.attr in ("shift", "pct_change", "diff"):
                    args = list(node.args) + [k.value for k in node.keywords if k.arg in ("periods",)]
                    a0 = args[0] if args else None
                    lag = _const_number(a0) if a0 is not None else 1.0
                    if isinstance(a0, ast.UnaryOp) and isinstance(a0.op, ast.USub):
                        res.errors.append(f"line {node.lineno}: {f.attr}(-...) looks into the future")
                    elif lag is not None and lag < 0:
                        res.errors.append(f"line {node.lineno}: {f.attr}({lag:g}) looks into the future")
                    elif a0 is not None and lag is None and not _is_params_ref(a0):
                        res.errors.append(f"line {node.lineno}: {f.attr}() periods must be a literal or a "
                                          "self.params value, so the check can see it is not negative")
                if f.attr == "fillna" and any(k.arg == "method" for k in node.keywords):
                    res.errors.append(f"line {node.lineno}: fillna(method=...) can back-fill from later bars")
                if f.attr in ("rolling", "expanding", "ewm") and any(
                        k.arg == "center" and not (isinstance(k.value, ast.Constant) and k.value.value is False)
                        for k in node.keywords):
                    res.errors.append(f"line {node.lineno}: {f.attr}(center=...) can use future bars")
                if f.attr in FULL_SAMPLE_STATS:
                    chain = _receiver_chain(f.value)
                    axis1 = any(k.arg == "axis" and getattr(k.value, "value", None) in (1, "columns")
                                for k in node.keywords)
                    if not (set(chain) & WINDOW_METHODS) and not axis1:
                        res.errors.append(
                            f"line {node.lineno}: .{f.attr}() over the whole sample can leak future information; "
                            "use rolling/expanding windows")
        elif isinstance(node, ast.Subscript):
            sl = node.slice
            if isinstance(sl, ast.Slice) and sl.step is not None:
                res.errors.append(f"line {node.lineno}: stepped or reversed slicing ([::-1]) is not allowed")
            elif isinstance(sl, ast.Slice) and sl.lower is not None and not (
                    isinstance(sl.lower, ast.UnaryOp) and isinstance(sl.lower.op, ast.USub)):
                res.errors.append(f"line {node.lineno}: slicing from a later start ([k:]) misaligns bars")
            elif isinstance(sl, ast.BinOp) and isinstance(sl.op, ast.Add):
                res.errors.append(f"line {node.lineno}: [i + k] indexing may read a future bar")
    if not has_subclass:
        res.errors.append("no class subclassing BaseSignalGenerator found")
    return res


PROMPT = """You are implementing a published trading strategy for an open research catalog.
Write ONE Python module that defines a subclass of BaseSignalGenerator
(from leptokurtic.strategy_base import BaseSignalGenerator).

Rules:
- The harness trades ONE US instrument (daily bars, e.g. SPY). Implement the paper's time-series rule
  for that instrument; do not invent other assets or data.
- Implement calculate_indicators(df), generate_entry_signals(df) -> pd.Series of +1/-1/0,
  generate_exit_signals(df) -> pd.Series of bool. df has columns open, high, low, close, volume.
- Use ONLY information available at each bar's close: no negative shifts, no centered windows,
  no statistics over the whole sample, no bfill, no slicing like [1:] or [::-1]. Lags must be literals or
  self.params values. Do NOT shift for execution: the base class does that.
- Positions: +1 opens a long, -1 a short; an entry opposite to the open position reverses it; an entry in
  the same direction while already in that position is ignored; the exit signal closes to flat.
- Imports: numpy, pandas, math, typing only. No files, network, or randomness.
- Put every tunable number in the class attribute `params` with the value stated in the source.
  If the source does not state a value, choose a conventional default and mark it "# ASSUMED".
- Set `name` and `source_card` = "{card_id}". Add a docstring that lists which rules come from the
  source and which are ASSUMED. Return only the code in one ```python block, under about 150 lines.
- FIDELITY COMES FIRST. If the paper's signal cannot be implemented faithfully as a rule on one instrument's
  daily OHLCV with numpy/pandas (for example it needs a trained machine-learning model, several assets,
  options, fundamentals, news, or rules that the card does not state), do NOT write a proxy, stand-in or
  "inspired by" strategy. Reply with exactly one line instead:
  CANNOT_IMPLEMENT: <one-sentence reason>

STRATEGY CARD (facts extracted from the source, with quotes):
{card}
"""


def card_brief(card: dict) -> str:
    """Compact text of the facts a code generator may use."""
    p, x = card.get("paper", {}), card.get("extraction", {})
    lines = [f"Title: {p.get('title') or card.get('title')}", f"Source: {p.get('url') or card.get('url')}"]
    for k in ("families", "methods", "instruments"):
        if x.get(k):
            lines.append(f"{k}: {', '.join(x[k])}")
    for k, v in x.items():
        if isinstance(v, dict) and v.get("value") not in (None, False):
            lines.append(f"{k}: {v['value']}  <- \"{(v.get('snippet') or '')[:200]}\"")
    if p.get("abstract") and not card.get("fulltext_excerpt"):
        lines.append("Abstract: " + p["abstract"][:3000])
    if card.get("fulltext_excerpt"):
        lines.append("FULL TEXT (from a licensed PDF; implement the rules exactly as written here):\n"
                     + card["fulltext_excerpt"])
    for k in ("concept", "originator", "portfolio", "summary"):       # practitioner reviews
        if card.get(k):
            lines.append(f"{k}: {card[k]}")
    return "\n".join(lines)


def extract_code(text: str) -> str:
    """The Python inside a model reply: a ```python / ```py / bare ``` block, or a reply cut off before its closing
    fence (it hit the token limit). Without this a reply wrapped in fences fails as "syntax error, line 1"."""
    m = re.search(r"```[ \t]*(?:python3?|py)?[ \t]*\n(.*?)```", text, re.S | re.I)
    if m:
        return m.group(1).strip() + "\n"
    m = re.search(r"```[ \t]*(?:python3?|py)?[ \t]*\n(.*)", text, re.S | re.I)     # opening fence, no closing one
    return (m.group(1) if m else text).strip() + "\n"


def generate(card: dict, out_dir: str | Path = "strategies/generated") -> tuple[Path | None, CheckResult]:
    """Generate, check and (if clean) save a strategy for a card. Requires an LLM provider."""
    from leptokurtic.extract import llm

    if not llm.enabled():
        raise RuntimeError("set LEPTO_LLM_PROVIDER and an API key to generate code")
    card_id = card.get("id", "strategy")
    reply, stop = llm.call_with_stop(PROMPT.format(card_id=card_id, card=card_brief(card)), max_tokens=8000)
    m = re.search(r"CANNOT_IMPLEMENT:\s*(.+)", reply)
    if m and "class " not in reply:
        return None, CheckResult(errors=[f"not implementable faithfully: {m.group(1).strip()[:200]}"])
    if stop == "max_tokens":
        return None, CheckResult(errors=[TRUNCATED])
    code = extract_code(reply)
    res = static_check(code)
    if PROXY_WORDS.search(code):
        res.errors.append("the code describes itself as a proxy or stand-in, not the paper's rules")
    if not res.ok:
        return None, res
    out = Path(out_dir) / f"{card_id.replace('-', '_')}.py"
    out.parent.mkdir(parents=True, exist_ok=True)
    header = (f'# GENERATED by theleptokurtic codegen on {date.today().isoformat()} from card "{card_id}".\n'
              f"# STATUS: UNVERIFIED. Passed static look-ahead/sandbox checks; not yet run through the\n"
              f"# validation harness. Warnings: {len(res.warnings)}. Review before use.\n")
    out.write_text(header + code, encoding="utf-8")
    return out, res


# --- Daily batch: which papers get code ------------------------------------------------------------
# The harness backtests one instrument, so only time-series strategy families are eligible.
SINGLE_ASSET_FAMILIES = {"momentum", "trend_following", "mean_reversion", "volatility", "seasonality_calendar",
                         "technical_indicators", "regime_macro"}
# Families that need many assets at once (rank, pair, allocate) cannot be judged on one instrument.
MULTI_ASSET_FAMILIES = {"factor_investing", "stat_arb_pairs", "allocation_portfolio", "value_fundamental",
                        "carry_term_structure", "microstructure_execution"}
# Strategies whose signal needs data the harness does not have (it has daily OHLCV of one instrument). Testing a
# price-only stand-in would give the paper a verdict for a strategy it never proposed.
NEEDS_OTHER_DATA = re.compile(
    r"\b(options?|implied vol\w*|implied correlation|dispersion|volatility surface|skew|vix|variance swaps?|"
    r"intraday|high[- ]frequency|minute|tick data|order[- ]?book|limit order|news|sentiment|text(ual)?|twitter|"
    r"earnings|fundamentals?|accounting|analysts?|crypto\w*|bitcoin|perpetual|funding rate)\b", re.I)
# The harness tests on SPY (US large-cap equity). A paper about another market, or one that rotates or ranks
# several assets, would be judged on the wrong instrument, so it waits until the harness can load that market.
NOT_SPY = re.compile(r"\b(commodit\w*|treasur\w*|bonds?|fixed[- ]income|credit|currenc\w*|forex|fx|rates?|"
                     r"rotation|factors?|sectors?|industr\w*|stocks? (selection|picking)|small[- ]cap|emerging|"
                     r"international|global|europe\w*|china|chinese|japan\w*|india\w*)\b", re.I)
# Papers whose signal is a trained model. The sandbox allows numpy/pandas only, so the code could only be a
# proxy, and a proxy's verdict would be wrongly credited to the paper.
NEEDS_MODEL = re.compile(r"\b(lightgbm|xgboost|catboost|gradient boost\w*|random forest|neural|deep|lstm|gru|cnn|"
                         r"transformers?|attention|reinforcement|marl|llm|gpt\w*|genai|language models?|"
                         r"machine learning|wavelet|jepa|diffusion|autoencoder)\b", re.I)
PROXY_WORDS = re.compile(r"\b(proxy|stand-in|not a replication|inspired by|approximat\w+ the (paper|model))\b", re.I)
TRUNCATED = "reply cut off at the length limit (will be retried)"
ATTEMPTS = "codegen_attempts.jsonl"


def attempted(catalog_dir: str | Path) -> set[str]:
    f = Path(catalog_dir) / ATTEMPTS
    if not f.exists():
        return set()
    import json
    return {json.loads(line)["id"] for line in f.read_text(encoding="utf-8").splitlines() if line.strip()}


def record_attempt(catalog_dir: str | Path, card_id: str, ok: bool, detail: str) -> None:
    import json
    with (Path(catalog_dir) / ATTEMPTS).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"id": card_id, "date": date.today().isoformat(), "ok": ok, "detail": detail[:300]}) + "\n")


def candidates(cat, limit: int = 3, generated_dir: str | Path = "strategies/generated") -> list:
    """Best-scored accepted cards with enough facts, a single-instrument strategy family and US stocks/ETFs/
    futures, that have no generated code yet and were not tried before. Highest score first."""
    from leptokurtic.metrics import display_grade
    done = attempted(cat.root) | {f.stem.replace("_", "-") for f in Path(generated_dir).glob("*.py")}
    out = []
    for c in cat.cards:
        if c.id in done or c.triage.decision.value != "accept":
            continue
        if display_grade(c.score.grade, c.score.coverage) == "NI":
            continue
        fams = set(c.extraction.families)
        if not SINGLE_ASSET_FAMILIES & fams or MULTI_ASSET_FAMILIES & fams:
            continue
        if c.score.total < 25:                             # grade E: too little evidence to be worth testing yet
            continue
        if re.search(r"cross[- ]section|portfolio|pairs?\b|long[- ]short|rank\w*|screen\w*|holdings|13f|"
                     r"overreaction|stock (prediction|selection|picking)|risk premium", c.paper.title, re.I):
            continue
        if NEEDS_OTHER_DATA.search(" ".join([c.paper.title, c.extraction.summary or "", c.paper.abstract or ""])):
            continue                                       # daily prices of one instrument cannot test it
        if NOT_SPY.search(c.paper.title) or NEEDS_MODEL.search(c.paper.title):
            continue
        if not {a.value for a in c.triage.asset_classes} & {"equities", "etfs", "futures"}:
            continue
        out.append(c)
    out.sort(key=lambda c: c.score.total, reverse=True)
    return out[:limit]
