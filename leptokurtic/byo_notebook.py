"""Step 3 of the full-text ladder: the "Paper → Python" Colab notebook (bring your own paper).

Privacy by design: the PDF is uploaded only to the user's own Colab session; nothing reaches
The Leptokurtic. If the user supplies their own LLM key, the text goes to that provider under
their account. Without a key, the notebook falls back to a labelled starter template.
Only facts with quotes can flow back, through the public "Submit facts" issue form.
"""

from __future__ import annotations

from leptokurtic.notebooks import BACKTEST, CHECKS, NEXT_STEPS, _code, _md

INSTALL = '%pip install -q "theleptokurtic[pdf,data] @ git+https://github.com/{repo}" matplotlib'

UPLOAD = '''# Upload the PDF to THIS Colab session only. In local Jupyter, set PDF_PATH instead.
PDF_PATH = ""
TITLE = "Paste the paper's title here"      # helps detect the strategy family
try:
    from google.colab import files
    uploaded = files.upload()
    PDF_PATH = next(iter(uploaded))
except ImportError:
    pass
print("Using:", PDF_PATH)'''

EXTRACT = '''import numpy as np, pandas as pd, matplotlib.pyplot as plt
from leptokurtic.fulltext import pdf_text, strip_references
from leptokurtic.extract import heuristic
from leptokurtic.schema import RawPaper, Source
from leptokurtic.triage import triage
from leptokurtic.score import score

raw, pages = pdf_text(PDF_PATH)
body = " ".join(strip_references(raw).split())
paper = RawPaper(source=Source.MANUAL, source_id="local", title=TITLE, abstract=body)
facts = heuristic.extract(paper)
facts.text_basis = "full_text"
s = score(paper, facts, triage(paper))
FIELDS = ["sharpe", "t_stat", "sample_start", "sample_end", "sample_years", "out_of_sample",
          "walk_forward", "multiple_testing", "transaction_costs", "code_url"]
rows = [(k, getattr(facts, k).value, (getattr(facts, k).snippet or "")[:160]) for k in FIELDS]
print(f"{pages} pages read | families: {facts.families} | methods: {facts.methods}")
print(f"Credibility grade (rubric v{s.rubric_version}): {s.grade}  {s.total:.0f}/100")
display(pd.DataFrame(rows, columns=["fact", "value", "quote from the paper"]))'''

LLM = '''# OPTIONAL: with your own LLM key the code follows the paper's exact rules.
# The paper's text then goes to that provider under YOUR account. Press Enter to skip.
import os, getpass
key = getpass.getpass("Anthropic API key (Enter to skip): ")
if key:
    os.environ["LEPTO_LLM_PROVIDER"] = "anthropic"
    os.environ["ANTHROPIC_API_KEY"] = key
from leptokurtic.extract import llm
if llm.enabled():
    facts = llm.refine(paper, facts)       # keeps a value only if its quote is found verbatim
print("LLM:", "on" if llm.enabled() else "off, a starter template will be used")'''

GENERATE = '''from leptokurtic.codegen import generate, static_check
from leptokurtic.notebooks import TEMPLATES, pick_template

HEADER = "\\n".join(["from leptokurtic.strategy_base import BaseSignalGenerator",
                    "import numpy as np", "import pandas as pd", "", ""])
code = ""
if llm.enabled():
    card = {"id": "my_paper", "paper": {"title": TITLE, "url": "your PDF"},
            "extraction": facts.model_dump(mode="json"), "fulltext_excerpt": body[:20000]}
    path, result = generate(card, out_dir=".")
    print("Generated:", path, "| errors:", result.errors, "| warnings:", result.warnings)
    code = open(path).read() if path else ""
if not code:
    name, template = TEMPLATES[pick_template(facts.families)]
    code = HEADER + template
    print(f"Starter template: {name}. Replace the lines marked # STARTER with the paper's rules.")
check = static_check(code)
print("Look-ahead and sandbox check:", "PASS" if check.ok else f"FAIL {check.errors}")
print(code)'''

RUN = '''import yfinance as yf
from leptokurtic.strategy_base import BaseSignalGenerator

ns = {}
exec(code, ns)                      # defines the class; it passed the static check above
cls = next(v for v in ns.values()
           if isinstance(v, type) and issubclass(v, BaseSignalGenerator) and v is not BaseSignalGenerator)
strategy = cls()
strategy.name = getattr(strategy, "name", cls.__name__)

def load_daily(ticker, start="2000-01-01"):
    df = yf.download(ticker, start=start, auto_adjust=True, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()

TICKER = "SPY"                      # try QQQ, IWM, GLD, TLT, ES=F
data = load_daily(TICKER)'''

SHARE = '''# Share the FACTS (never the PDF) if this paper is in The Leptokurtic's catalog.
import urllib.parse
CARD_ID = ""                        # end of the paper's page address, e.g. trading-signals-in-vix-futures
if CARD_ID:
    q = {"template": "submit-facts.yml", "title": f"Facts: {CARD_ID}", "card_id": CARD_ID}
    for fld, qfld, ev in [("sharpe", "sharpe_quote", facts.sharpe), ("t_stat", "t_quote", facts.t_stat)]:
        if ev.value is not None:
            q[fld], q[qfld] = ev.value, (ev.snippet or "").strip("… ")
    if facts.sample_start.value and facts.sample_end.value:
        q["sample_start"], q["sample_end"] = facts.sample_start.value, facts.sample_end.value
        q["sample_quote"] = (facts.sample_years.snippet or "").strip("… ")
    print("Check the quotes, then open this link to submit:")
    print("https://github.com/{repo}/issues/new?" + urllib.parse.urlencode(q))'''


def build_paper_to_python(repo: str, site_url: str = "https://theleptokurtic.com") -> dict:
    intro = (
        "# Paper → Python\n\n"
        "Turn a trading paper you are allowed to read into a **tested Python strategy**.\n\n"
        "**Privacy:** your PDF is uploaded only to *your own* Colab session. Nothing is sent to The Leptokurtic. "
        "If you add your own LLM key, the text goes to that provider under your account.\n\n"
        "**You get:** the paper's key facts with quotes, a credibility grade, Python code that passed our "
        "look-ahead checks, a backtest after costs, and honesty checks.\n\n"
        f"How it works: [{site_url}/paper-to-python.html]({site_url}/paper-to-python.html)")
    cells = [
        _md(intro),
        _md("## 1. Install"), _code(INSTALL.format(repo=repo)),
        _md("## 2. Upload your PDF"), _code(UPLOAD),
        _md("## 3. Read the paper: facts, quotes and a grade"), _code(EXTRACT),
        _md("## 4. (Optional) Use your own LLM for the exact rules"), _code(LLM),
        _md("## 5. Generate the strategy and check it for look-ahead bias"), _code(GENERATE),
        _md("## 6. Backtest after costs"), _code(RUN), _code(BACKTEST),
        _md("## 7. Honesty checks"), _code(CHECKS),
        _md("## 8. Give back (optional, facts only)"), _code(SHARE.replace("{repo}", repo)),
        _md(NEXT_STEPS),
    ]
    return {"cells": cells,
            "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                         "language_info": {"name": "python"}, "theleptokurtic": {"kind": "paper-to-python"}},
            "nbformat": 4, "nbformat_minor": 5}
