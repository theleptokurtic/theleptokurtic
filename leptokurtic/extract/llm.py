"""Optional LLM refinement of an Extraction (off unless an API key is configured).

Anti-hallucination contract:
  * The model sees only the paper's own text and must quote a snippet for every value.
  * We keep a value only if its snippet is found verbatim in the text and, for numbers,
    the number appears inside that snippet. Anything else is discarded, not "trusted".
  * The summary is our own words (allowed), capped at 60 words, and labelled as LLM-written.

Configure with environment variables:
  LEPTO_LLM_PROVIDER = anthropic | openai     (default: disabled)
  ANTHROPIC_API_KEY / OPENAI_API_KEY
  LEPTO_LLM_MODEL    = model id (default per provider below)
"""

from __future__ import annotations

import json
import os
import re
import urllib.request

from leptokurtic.schema import Evidence, Extraction, RawPaper
from leptokurtic.triage import paper_text

DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5", "openai": "gpt-4.1-mini"}
FIELDS = ["sharpe", "t_stat", "sample_start", "sample_end", "sample_years", "out_of_sample",
          "walk_forward", "multiple_testing", "transaction_costs", "capacity", "code_url", "data_public", "factor_model"]

PROMPT = """You extract facts from a quantitative finance paper for a research catalog.
Return ONLY a JSON object with these keys: {fields}, "summary".
For each fact key return {{"value": <number|boolean|string|null>, "snippet": "<exact quote from the text, <=200 chars>"}}
or null if the text does not state it. Never infer or guess; null is the correct answer when unsure.
"summary": at most 60 words in your own words: the signal, the market, the test period, the headline result
and the main caveat. No hype.

TEXT:
{text}"""


def provider() -> str:
    """LEPTO_LLM_PROVIDER if set; otherwise anthropic when only ANTHROPIC_API_KEY is present."""
    prov = os.getenv("LEPTO_LLM_PROVIDER", "").strip().lower()
    if not prov and os.getenv("ANTHROPIC_API_KEY"):
        prov = "anthropic"
    return prov


def enabled() -> bool:
    prov = provider()
    return (prov == "anthropic" and bool(os.getenv("ANTHROPIC_API_KEY"))) or (
        prov == "openai" and bool(os.getenv("OPENAI_API_KEY")))


def _call(prompt: str, max_tokens: int = 1200) -> str:
    return call_with_stop(prompt, max_tokens)[0]


def call_with_stop(prompt: str, max_tokens: int = 1200) -> tuple[str, str | None]:
    """Reply text and why it stopped ("max_tokens" means it was cut off at the length limit)."""
    prov = provider()
    model = os.getenv("LEPTO_LLM_MODEL", DEFAULT_MODELS[prov])
    if prov == "anthropic":
        url = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/") + "/v1/messages"
        body = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}
        headers = {"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
    else:
        url = "https://api.openai.com/v1/chat/completions"
        body = {"model": model, "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}]}
        headers = {"authorization": f"Bearer {os.environ['OPENAI_API_KEY']}", "content-type": "application/json"}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=90) as r:
        data = json.loads(r.read())
    if prov == "anthropic":
        return "".join(b.get("text", "") for b in data.get("content", [])), data.get("stop_reason")
    ch = data["choices"][0]
    return ch["message"]["content"], ("max_tokens" if ch.get("finish_reason") == "length" else ch.get("finish_reason"))


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def verify(value, snippet: str | None, text: str) -> bool:
    """Keep a model-proposed fact only if its quote is really in the text."""
    if value is None or not snippet:
        return False
    if _norm(snippet).strip("…. ") not in _norm(text):
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        nums = [float(x) for x in re.findall(r"(?<!\d)-?\d+(?:\.\d+)?", snippet)]
        return any(abs(n - float(value)) < 1e-9 for n in nums) or (
            # sample_years may be computed from two years in the snippet
            len(nums) >= 2 and abs((max(nums) - min(nums)) - float(value)) < 1e-9)
    return True


def extraction_enabled() -> bool:
    """AI reading of every new paper costs far more than code writing (dozens to hundreds of papers a day),
    so it needs an explicit LEPTO_LLM_PROVIDER; an API key alone only switches on the capped code step."""
    return bool(os.getenv("LEPTO_LLM_PROVIDER", "").strip()) and enabled()


def refine(p: RawPaper, base: Extraction) -> Extraction:
    """Merge verified LLM facts over the heuristic extraction. Heuristic values win ties."""
    if not extraction_enabled():
        return base
    text = paper_text(p)
    try:
        raw = _call(PROMPT.format(fields=", ".join(f'"{f}"' for f in FIELDS), text=text[:20000]))
        data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    except Exception:          # network/parse errors must never break the pipeline
        return base
    out = base.model_copy(deep=True)
    for f in FIELDS:
        item = data.get(f) or {}
        cur: Evidence = getattr(out, f)
        if cur.value is None and isinstance(item, dict) and verify(item.get("value"), item.get("snippet"), text):
            setattr(out, f, Evidence(value=item["value"], snippet=item["snippet"], method="llm"))
    summ = data.get("summary")
    if isinstance(summ, str) and summ.strip():
        out.summary = " ".join(summ.split()[:60])
    return out
