# Testing

```powershell
pip install -e ".[test]"
pytest
ruff check src tests
race verify
```

Suites: `tests/unit` (parser, index, search, budget, memory, tasks, workspace,
providers, verification, config errors), `tests/integration` (full offline CLI
workflow incl. `providers`/`doctor`/`ask`/`run` failure paths without a server),
`tests/benchmarks` (harness smoke). Malformed config, missing providers, invalid
paths, syntax errors, budget enforcement, stale memory, failed commands, patch
conflicts, and dirty trees are all covered.
