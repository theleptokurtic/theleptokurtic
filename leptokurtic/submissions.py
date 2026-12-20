"""Step 2 of the full-text ladder: author- and reader-verified facts via GitHub issue forms.

Flow (automated by .github/workflows/submissions.yml):
  1. Someone opens the "Submit facts / claim a paper" form from a card's page.
  2. The bot runs `lepto check-submission` and comments with a check report: does the card exist,
     does every number appear inside its own quote, are years and links plausible.
  3. A maintainer reads it and adds the label `approved`.
  4. The bot runs `lepto apply-submission`: facts are written to the card with method "author" or
     "reader", the card is rescored and badged, the change is committed, and the issue is closed.

The issue body is treated strictly as data: it is parsed, never executed or evaluated.
"""

from __future__ import annotations

import re
from datetime import date

from leptokurtic.catalog import Catalog
from leptokurtic.extract.llm import verify
from leptokurtic.schema import Evidence
from leptokurtic.score import score

FIELDS = {
    "Card ID": "card_id", "Your relationship to the paper": "role",
    "Sharpe ratio (annualised, as reported)": "sharpe", "Quote supporting the Sharpe ratio": "sharpe_quote",
    "t-statistic of the main result": "t_stat", "Quote supporting the t-statistic": "t_quote",
    "Test period start year": "sample_start", "Test period end year": "sample_end",
    "Quote supporting the test period": "sample_quote",
    "Out-of-sample or walk-forward test?": "oos", "Quote supporting the out-of-sample answer": "oos_quote",
    "Are transaction costs included in the results?": "costs",
    "Quote supporting the cost answer (ideally with the assumed cost, e.g. bps per trade)": "costs_quote",
    "Link to code (GitHub, GitLab, journal replication package)": "code_url",
    "Is the data publicly available?": "data_public", "Anything else (optional)": "notes",
}
MAX_QUOTE = 400
CODE_HOST = re.compile(r"https://(github\.com|gitlab\.com|bitbucket\.org|doi\.org|zenodo\.org|osf\.io"
                       r"|[\w.-]+\.(edu|org|com))/\S+$")


def parse_issue_form(body: str) -> dict[str, str]:
    """GitHub renders issue forms as '### Label\\n\\nvalue' blocks; '_No response_' means empty."""
    out: dict[str, str] = {}
    for label, value in re.findall(r"^###\s+(.+?)\s*\n(.*?)(?=^###\s|\Z)", body or "", flags=re.M | re.S):
        key = FIELDS.get(label.strip())
        if not key:
            continue
        v = value.strip()
        if v in ("_No response_", "None", "Not stated"):
            v = ""
        out[key] = v.strip().strip('"“”').strip() if key.endswith("quote") else v
    return out


def _num(s: str) -> float | None:
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*", s or "")
    return float(m.group(1)) if m else None


def check(sub: dict, cat: Catalog) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    card = next((c for c in cat.cards if c.id == sub.get("card_id", "").strip()), None)
    if card is None:
        errors.append(f"No card with ID `{sub.get('card_id', '')}`. Copy it from the end of the paper's page address.")
    if not sub.get("role"):
        errors.append("Please say whether you are an author or a reader.")
    pairs = [("sharpe", "sharpe_quote", "Sharpe ratio"), ("t_stat", "t_quote", "t-statistic"),
             ("sample_start", "sample_quote", "test period start"), ("sample_end", "sample_quote", "test period end")]
    n_facts = 0
    for vk, qk, label in pairs:
        raw, quote = sub.get(vk, ""), sub.get(qk, "")
        if not raw:
            continue
        val = _num(raw)
        if val is None:
            errors.append(f"{label}: `{raw}` is not a number.")
            continue
        if not quote:
            errors.append(f"{label}: a supporting quote is required.")
        elif not verify(val, quote, quote):
            errors.append(f"{label}: the number {raw} does not appear in its quote.")
        n_facts += 1
    for k in ("sharpe_quote", "t_quote", "sample_quote", "oos_quote", "costs_quote"):
        if len(sub.get(k, "")) > MAX_QUOTE:
            errors.append(f"`{k}` is longer than {MAX_QUOTE} characters: quote just the key sentence.")
    s0, s1 = _num(sub.get("sample_start", "")), _num(sub.get("sample_end", ""))
    if s0 and s1 and not (1900 <= s0 < s1 <= date.today().year):
        errors.append("The test period years look wrong (start must be before end, between 1900 and this year).")
    for k, label in (("oos", "out-of-sample"), ("costs", "costs")):
        if sub.get(k, "").startswith("Yes") and not sub.get(f"{k}_quote"):
            errors.append(f"{label}: please add the quote that shows it.")
        if sub.get(k):
            n_facts += 1
    url = sub.get("code_url", "")
    if url:
        n_facts += 1
        if not CODE_HOST.match(url):
            warnings.append("The code link is not a recognised code host; the maintainer will check it.")
    if n_facts == 0:
        errors.append("No facts were filled in.")
    if card is not None and card.verification and card.verification.get("status"):
        warnings.append(f"This card is already {card.verification['status']}; approving will update it.")
    return errors, warnings


def report(sub: dict, cat: Catalog) -> tuple[str, bool]:
    errors, warnings = check(sub, cat)
    lines = ["### Automatic check", ""]
    if errors:
        lines += ["❌ **Please fix before review:**", *[f"- {e}" for e in errors]]
    else:
        lines += ["✅ The numbers match their quotes and the card exists. A maintainer will review and add `approved`."]
    if warnings:
        lines += ["", "⚠️ Notes:", *[f"- {w}" for w in warnings]]
    lines += ["", "_Edit the issue to fix anything above; the check re-runs automatically._"]
    return "\n".join(lines), not errors


def apply(sub: dict, cat: Catalog, issue: int, github_user: str) -> dict:
    errors, _ = check(sub, cat)
    if errors:
        raise ValueError("; ".join(errors))
    card = next(c for c in cat.cards if c.id == sub["card_id"].strip())
    method = "author" if sub["role"].startswith("I am an author") else "reader"
    x = card.extraction
    if sub.get("sharpe"):
        x.sharpe = Evidence(value=_num(sub["sharpe"]), snippet=sub["sharpe_quote"], method=method)
    if sub.get("t_stat"):
        x.t_stat = Evidence(value=_num(sub["t_stat"]), snippet=sub["t_quote"], method=method)
    s0, s1 = _num(sub.get("sample_start", "")), _num(sub.get("sample_end", ""))
    if s0 and s1:
        q = sub.get("sample_quote")
        x.sample_start = Evidence(value=int(s0), snippet=q, method=method)
        x.sample_end = Evidence(value=int(s1), snippet=q, method=method)
        x.sample_years = Evidence(value=float(s1 - s0), snippet=q, method=method)
    oos = sub.get("oos", "")
    if oos.startswith("Yes, walk"):
        x.walk_forward = Evidence(value=True, snippet=sub.get("oos_quote"), method=method)
        x.out_of_sample = Evidence(value=True, snippet=sub.get("oos_quote"), method=method)
    elif oos.startswith("Yes"):
        x.out_of_sample = Evidence(value=True, snippet=sub.get("oos_quote"), method=method)
    elif oos == "No":
        x.out_of_sample = Evidence(value=False, snippet=sub.get("oos_quote") or "submitter: no out-of-sample test",
                                   method=method)
    if sub.get("costs") == "Yes":
        x.transaction_costs = Evidence(value=True, snippet=sub.get("costs_quote"), method=method)
    if sub.get("code_url"):
        x.code_url = Evidence(value=sub["code_url"], snippet=f"submitted by the {method} in issue #{issue}",
                              method=method)
    if sub.get("data_public") == "Yes":
        x.data_public = Evidence(value=True, snippet=f"stated by the {method} in issue #{issue}", method=method)
    if x.text_basis == "abstract":
        x.text_basis = "verified_submission"
    card.score = score(card.paper, x, card.triage)
    card.verification = {**(card.verification or {}), "status": f"{method}-verified", "by": github_user,
                         "issue": issue, "date": date.today().isoformat()}
    card.last_updated = date.today()
    cat.save_card(card)
    cat.event("facts_verified", card, detail=f"{card.verification['status']} via issue #{issue} by {github_user}")
    return {"id": card.id, "status": card.verification["status"], "grade": card.score.grade, "score": card.score.total}
