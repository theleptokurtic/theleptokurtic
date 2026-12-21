# The Leptokurtic

**Every claim, followed to a verdict.** An open research catalog of quantitative trading research for US equities, ETFs and futures. It runs at [theleptokurtic.com](https://theleptokurtic.com).

Most backtests don't survive new data. Each existing tool covers one link of the chain: databases summarise ideas, replication projects re-test one asset class, curated lists only link, and AI agents generate code with unreliable results. This project covers the whole chain in the open:

```
Discovered → Carded → Scored → Replicated → Verdict → Monitored
```

| Stage | What happens | Status |
|---|---|---|
| **Discovered** | Daily search of arXiv and OpenAlex (journals, SSRN, NBER). Triage keeps empirical strategy papers on US equities, ETFs and futures, and logs every rejection with its reason. | ✅ v0.1 |
| **Carded** | Key facts (Sharpe, t-stat, sample, out-of-sample, costs, code) extracted into a strategy card, **each with the exact quote it came from**. An optional LLM pass keeps a value only if its quote appears word for word in the paper. | ✅ v0.1 |
| **Scored** | A deterministic 0–100 credibility score (rubric v1): t > 3 hurdle, sample length, validation, costs, transparency, peer review. Unknown facts score zero, and coverage is shown. | ✅ v0.1 |
| **Replicated** | External: 105 Oxford Capital Strategies practitioner reviews linked and ranked. In-house: paper-to-code generation behind static look-ahead and sandbox checks. | 🟡 external ✅ · in-house harness v0.2 |
| **Verdict** | APPROVE / CONDITIONAL / REJECT from walk-forward, block-bootstrap Monte Carlo and PBO. The decision rule ships in `leptokurtic/replicate.py`. | 🟡 rule ✅ · metrics v0.2 |
| **Monitored** | Quarterly re-runs to measure post-publication decay. | ⏳ v0.3 |

It also hosts an **interactive A–Z glossary of 1,616 quant and hedge fund terms**. It offers instant search by name, browsing by letter or topic, expandable cards, cross-reference links, rendered formulas and a deep link to every term.

Every entry also gets a **beginner-friendly Jupyter notebook**: free data, a strategy written against one simple interface, a backtest after costs, an equity curve, a look-ahead truncation test and an out-of-sample check. The site has *Copy code*, *Download .ipynb* and *Open in Colab* buttons on every page, a ten-minute learning path, and hover definitions for every technical term.

## Follow

- Website: [theleptokurtic.com](https://theleptokurtic.com) · [Today's 3 papers](https://theleptokurtic.com/today.html) · [weekly summary](https://theleptokurtic.com/whats-new.html)
- Feeds: [daily picks](https://theleptokurtic.com/daily.xml) · [weekly](https://theleptokurtic.com/feed.xml) (no sign-up, no email collected)
- [LinkedIn](https://www.linkedin.com/company/theleptokurtic) · [X](https://x.com/theleptokurtic)
- Suggest a paper: [open the form](https://github.com/theleptokurtic/theleptokurtic/issues/new?template=suggest-paper.yml) (a link or DOI is enough)

## Quick start

```bash
git clone https://github.com/theleptokurtic/theleptokurtic && cd theleptokurtic
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

lepto stats                                  # what's in the catalog
lepto discover --source arxiv --limit 50     # find new papers (needs internet)
lepto reviews                                # refresh practitioner reviews
lepto build-site --out site                  # site + glossary + notebooks + Pagefind search (Node needed for search)
lepto add-fulltext <card-id> paper.pdf       # re-assess a card from a PDF you are licensed to read
lepto add-fulltext-dir ~/Downloads/papers     # same for a whole folder: each PDF is matched by DOI, arXiv id or title
lepto metrics                                # write today's row of the activity log (catalog/metrics/daily.csv)
lepto dedupe                                 # merge cards that are the same paper (preprint + journal version)
lepto fulltext-oa --limit 25                 # read legal open-access copies (arXiv, OpenAlex, Unpaywall)
lepto find-code --limit 30                   # find GitHub repos that cite each paper
python -m http.server -d site 8000           # open http://localhost:8000
pytest -q                                    # run the tests
```

Paper → code (needs an LLM key, see below):

```bash
export LEPTO_LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=...
lepto codegen statistical-arbitrage-for-multiple-co-integrated-stocks
lepto check-strategy strategies/generated/statistical_arbitrage_for_multiple_co_integrated_stocks.py
```

## Repository layout

```
leptokurtic/
  discover/        arXiv + OpenAlex clients (rate-limited, retrying, stdlib only)
  external/        Oxford Capital Strategies review parser (facts + our summaries, attributed)
  triage.py        in/out of scope with reasons          taxonomy.py   editable vocabularies
  extract/         heuristic extraction + verified LLM refinement
  score.py         credibility rubric v1                  chain.py      the six stages
  catalog.py       one JSON file per card, rejection log  replicate.py  verdict rule
  codegen.py       paper → code, AST look-ahead/sandbox checks
  strategy_base.py BaseSignalGenerator (signals shifted one bar, exactly once)
  notebooks.py     starter notebooks per entry (7 family templates + verified examples)
  data/providers.py  Yahoo now; Polygon / Databento / Norgate slots for first-rate data
  site/            static site generator, templates, glossary, CSS/JS
catalog/           the data: cards/*.json, rejected.jsonl, external/oxfordstrat.json, glossary/glossary.json (+ media)
strategies/        examples/ (verified) and generated/ (from codegen, UNVERIFIED until replicated)
notebooks/         generated .ipynb files (committed so Colab can open them)
config/queries.yaml  discovery queries (add yours by pull request)
scripts/           import_glossary.py (docx → JSON), fixture builders
tests/             45 tests, with real captured arXiv / OpenAlex / Oxford fixtures
```

## The full-text ladder

Most cards start from the abstract only. Three steps fill in the rest, without storing anyone's PDF:

1. **Open access, daily.** `lepto fulltext-oa` reads free legal copies; `lepto find-code` finds repos whose README cites the paper's arXiv ID or DOI (title-only matches are listed but don't score).
2. **Author/reader-verified.** The *Submit facts* issue form (`.github/ISSUE_TEMPLATE/submit-facts.yml`) collects each number with its quote. `submissions.yml` checks the quotes, and a maintainer's `approved` label applies them and adds a badge.
3. **Paper → Python.** `notebooks/paper_to_python.ipynb` runs in the reader's own Colab: upload a PDF, get facts, a grade, look-ahead-checked code and a backtest. Only facts the reader chooses to submit come back.

## Following the site, and its costs

- **What's new** (`whats-new.html`) and the **Atom feed** (`feed.xml`) summarise each completed week (Monday to Sunday):
  papers added, best grades, code written from papers and verdicts. Readers follow it in a feed reader or through an
  RSS-to-email service they choose; the project never collects email addresses.
- **Costs & support** (`costs.html`) is generated from `config/costs.yaml`: fill in the monthly amounts and, once they
  exist, the GitHub Sponsors / Open Collective links (empty links are not shown).

## Activity log

`catalog/metrics/daily.csv` has one row per day (catalog totals, grades, and that day's activity) and
`catalog/metrics/events-YYYY-MM.csv` one row per action on a paper (added, rejected with its reason, merged,
full text read, code found, verdict...). Both are written by the daily job, open in Excel or Google Sheets, and are
published at <https://theleptokurtic.com/activity.html>.

## Configuration

| Variable | Purpose |
|---|---|
| `LEPTO_CONTACT_EMAIL` | Sent to OpenAlex/arXiv as a polite contact address; required by Unpaywall for `fulltext-oa` |
| `GITHUB_TOKEN` | Optional locally for `find-code` (Actions provides it automatically) |
| `OPENALEX_API_KEY` | Optional OpenAlex key |
| `LEPTO_LLM_PROVIDER` = `anthropic` / `openai`, plus `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`, optional `LEPTO_LLM_MODEL` | Turns on verified LLM extraction and `lepto codegen` |
| `LEPTO_DATA_PROVIDER` = `yahoo` / `polygon` / `databento` / `norgate` | Market data for replication (premium adapters land with the data upgrade) |

## Deploy to theleptokurtic.com

See [DEPLOY.md](DEPLOY.md) for step-by-step instructions. In short: push to GitHub, connect the repo to a **Cloudflare Worker** (build command `bash cloudflare-build.sh`, deploy command `npx wrangler deploy`; `wrangler.jsonc` serves `./site`) or to **Cloudflare Pages** (same build command, output `site`), and attach `theleptokurtic.com`. A daily GitHub Action discovers papers and commits them, and every commit republishes the site.

## Roadmap

- **v0.2:** the validation harness (walk-forward, block-bootstrap Monte Carlo, PBO, Deflated Sharpe) fills `replication` on cards; Chen & Zimmermann open-source asset-pricing returns as the US equity factor baseline.
- **v0.3:** quarterly monitoring and decay charts; MCP server so AI agents can query the catalog; premium data adapters.
- **Options release:** options and volatility-surface strategies (deferred by design).

## Licences

Code: MIT ([LICENSE](LICENSE)). Catalog data and site text: CC BY 4.0 ([DATA_LICENSE.md](DATA_LICENSE.md)). arXiv metadata is CC0. OpenAlex abstracts are never republished. Practitioner reviews are © Oxford Capital Strategies Ltd and are reproduced as facts with attribution under their terms. The glossary is third-party content and is not covered by CC BY 4.0. KaTeX (MIT) is bundled for formulas. Nothing here is investment advice.
