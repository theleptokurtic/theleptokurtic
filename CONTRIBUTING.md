# Contributing

Thanks for helping make trading research more honest. There are three easy ways to help.

1. **Correct a card.** Use the *File a correction* link on any paper page. Quote the passage that shows the right value.
2. **Suggest papers or queries.** Add a query to `config/queries.yaml`, or open an issue with the paper's link.
3. **Implement a strategy.** Add a file to `strategies/examples/` that subclasses `BaseSignalGenerator`, then run `lepto check-strategy <file>`. Include a docstring listing which rules come from the source and which are assumed.

## Easiest way to help: submit facts

Open a paper on the site and press **Submit facts**, or pick one from the *Full text wanted* list. Give each number with the exact sentence it comes from. Never attach or paste the paper itself.

## Ground rules

- **Every number needs a quote.** Cards store the snippet that supports each value.
- **Unknown is not good.** Don't fill gaps with guesses. Leave the field empty.
- **No look-ahead.** Strategies must pass `lepto check-strategy` and the truncation test in `tests/`.
- **Respect sources.** Link to papers and reviews; never copy PDFs, charts or copyrighted prose.
- **Rubric changes are versioned.** If you change `score.py`, bump `RUBRIC_VERSION`, explain why in the PR, and run `lepto rescore`.

## Development

```bash
pip install -e ".[dev]"
ruff check leptokurtic tests strategies scripts
pytest -q
lepto build-site --out site --no-search && python -m http.server -d site 8000
```
