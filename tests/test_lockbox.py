"""The locked test job: hostile results are refused, honest ones reach the card only after review."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from leptokurtic import lockbox
from leptokurtic.catalog import Catalog

CODE = '''import pandas as pd
from leptokurtic.strategy_base import BaseSignalGenerator


class S(BaseSignalGenerator):
    name = "t"
    params = {"n": 50}

    def calculate_indicators(self, df):
        df["ma"] = df["close"].rolling(self.params["n"]).mean()
        return df

    def generate_entry_signals(self, df):
        return (df["close"] > df["ma"]).astype(int)

    def generate_exit_signals(self, df):
        return df["close"] < df["ma"]
'''
SHA = hashlib.sha256(CODE.encode()).hexdigest()
MAN = {"ticker": "SPY", "provider": "yahoo", "survivorship_risk": True, "first": "2000-01-03", "last": "2026-12-23",
       "rows": 6700, "prices_sha256": "0" * 64, "factors": False}


def doc(**over):
    r = {"status": "replicated", "oos_sharpe": 0.2, "is_sharpe": 0.6, "max_drawdown": -0.3, "mc_p_value": 0.2,
         "walk_forward_efficiency": 0.4, "verdict": "APPROVE", "verdict_reasons": ["trust me"],
         "red_flags": ["a < 0.3"], "walk_forward": {"windows": 300, "win_rate": 0.5},
         "bootstrap": {"ci_low": -0.2, "ci_high": 0.5}, "permutation": {"p_value": 0.3}}
    r.update(over)
    return {"schema": 1, "code_sha256": SHA, "result": r,
            "versions": {"python": "3.12.1", "numpy": "2", "pandas": "3", "pydantic": "2"}}


def raw(d):
    return json.dumps(d).encode()


def test_verdict_is_worked_out_again_not_believed():
    b = lockbox.check_result(raw(doc()), SHA, MAN)
    assert b["verdict"] == "REJECT" and "trust me" not in str(b["verdict_reasons"])
    assert b["data_provider"] == "yahoo" and b["red_flags"] == ["a < 0.3"]


@pytest.mark.parametrize("bad", [
    b"", b"not json", b"[" * 100_000, b"x" * 300_000, b'{"schema":1}' + b"extra", raw([1]),
    raw({**doc(), "note": "extra"}), raw({**doc(), "code_sha256": "0" * 64}), raw({**doc(), "versions": {}}),
    raw(doc(oos_sharpe=99)), raw(doc(mc_p_value=-1)), raw(doc(max_drawdown=0.4)), raw(doc(oos_sharpe=None)),
    raw(doc(oos_sharpe="<b>")), raw(doc(surprise=1)), raw(doc(red_flags=["<script>alert(1)</script>"])),
    raw(doc(red_flags=["see https://evil.example"])), raw(doc(red_flags=["x" * 500])), raw(doc(split={"a`b": 1})),
    raw(doc(walk_forward={"windows": "many"})), raw(doc(bootstrap={"ci_low": None, "ci_high": 1})), raw(doc(split=5)),
    raw(doc(orthogonality={"r2": "high"})), raw(doc(red_flags="none")), raw(doc(permutation=[1])),
    json.dumps(doc(oos_sharpe=float("nan"))).encode(), json.dumps(doc(split={"a": float("inf")})).encode(),
])
def test_hostile_results_are_refused(bad):
    with pytest.raises(lockbox.Refused):
        lockbox.check_result(bad, SHA, MAN)


@pytest.fixture
def job(tmp_path):
    cat = tmp_path / "catalog"
    (cat / "cards").mkdir(parents=True)
    ids = [f.stem for f in sorted(Path("catalog/cards").glob("*.json"))[:4]]
    for i in ids:
        shutil.copy(f"catalog/cards/{i}.json", cat / "cards")
    code, res = tmp_path / "code", tmp_path / "results"
    code.mkdir()
    res.mkdir()
    (res / "manifest.json").write_text(json.dumps(MAN))
    for i in ids[:3]:
        lockbox.strategy_file(code, i).write_text(CODE)
    lockbox.strategy_file(code, ids[1]).write_text("import os\n" + CODE)              # fails the safety check
    lockbox.strategy_file(res, ids[0]).with_suffix(".json").write_bytes(raw(doc()))   # honest; ids[2] has no result
    (code / "attempts.json").write_text(json.dumps(
        [{"id": i, "ok": n < 3, "detail": "saved" if n < 3 else "not implementable"} for n, i in enumerate(ids)]
        + [{"id": "../../etc/passwd", "ok": True, "detail": "saved"}, {"id": "not-a-card", "ok": True, "detail": "x"}]))
    return tmp_path, cat, code, res, ids


def test_propose_then_fold(job):
    from leptokurtic.codegen import attempted

    tmp, cat, code, res, ids = job
    gen = tmp / "generated"
    before = {f.name: f.read_bytes() for f in (cat / "cards").glob("*.json")}
    text = lockbox.propose(cat, code, res, gen)
    assert [f.stem for f in gen.glob("*.py")] == [ids[0].replace("-", "_")]
    assert [f.stem for f in (cat / "verdicts").glob("*.json")] == [ids[0]]
    assert before == {f.name: f.read_bytes() for f in (cat / "cards").glob("*.json")}, "cards change only after merging"
    assert "**REJECT**" in text and "fails the safety check" in text and "no result" in text and "etc" not in text
    assert attempted(cat) == set(ids)

    log = lockbox.fold_verdicts(cat, gen)
    assert log == [{"id": ids[0], "verdict": "REJECT", "status": "replicated"}]
    card = next(c for c in Catalog(cat).cards if c.id == ids[0])
    assert card.replication["verdict"] == "REJECT" and card.replication["versions"]["pandas"] == "3"
    assert lockbox.fold_verdicts(cat, gen) == [], "a second night changes nothing"

    f = lockbox.strategy_file(gen, ids[0])                      # edited after testing: the old verdict must not apply
    f.write_text(f.read_text() + "\n# edited\n")
    assert "skipped" in lockbox.fold_verdicts(cat, gen)[0]


def test_windows_line_endings_do_not_break_the_link(tmp_path):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_bytes(CODE.encode())
    b.write_bytes(CODE.replace("\n", "\r\n").encode())
    assert lockbox._sha(a) == lockbox._sha(b) == SHA


def test_container_flags_stay_locked():
    s = Path("sandbox/run.sh").read_text()
    for flag in ("--network none", "--read-only", "--cap-drop ALL", "no-new-privileges", "--user 65534:65534",
                 "--memory ", "--pids-limit", "timeout ", "head -c"):
        assert flag in s, f"sandbox/run.sh lost {flag!r}"
    assert "--env" not in s and " -e " not in s and "docker.sock" not in s and "--privileged" not in s


def test_write_job_fails_loudly_and_never_imports_the_code(tmp_path, monkeypatch):
    import sys

    from leptokurtic.extract import llm

    monkeypatch.setattr(llm, "enabled", lambda: False)
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY"):
        lockbox.write_batch("catalog", tmp_path, 1)
    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "call_with_stop", lambda p, max_tokens=0: ("```python\n" + CODE + "```", "end_turn"))
    cid = next(Path("catalog/cards").glob("*.json")).stem
    assert lockbox.write_batch("catalog", tmp_path, 1, cid) == [{"id": cid, "ok": True, "detail": "saved"}]
    assert lockbox.strategy_file(tmp_path, cid).is_file() and cid.replace("-", "_") not in sys.modules

    def boom(*a, **k):
        raise TimeoutError("busy")
    monkeypatch.setattr(llm, "call_with_stop", boom)
    with pytest.raises(SystemExit, match="every AI call failed"):
        lockbox.write_batch("catalog", tmp_path, 1, cid)
