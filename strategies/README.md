# Strategies

- `examples/`: hand-written, verified implementations. They pass `lepto check-strategy` and the truncation
  (look-ahead) test, and their docstrings list every simplification versus the source.
- `generated/`: output of `lepto codegen <card-id>`. **UNVERIFIED** until the validation harness replicates them.
  Each file carries a provenance header.

All strategies subclass `leptokurtic.strategy_base.BaseSignalGenerator`:
`calculate_indicators → generate_entry_signals → generate_exit_signals`. The base class shifts positions by one
bar exactly once, so a signal computed at bar *t*'s close trades from bar *t+1*.
