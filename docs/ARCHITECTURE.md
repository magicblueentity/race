# Architecture

```
task text
   │  extract_terms (symbols, files, errors, keywords)
   ▼
index.db (SQLite: files + symbols, incremental by sha256)
   │  BM25 lexical ─┐
   │  exact symbol ─┼─► weighted score ─► dedupe ─► budget knapsack ─► manifest
   │  call-graph ───┤      (deterministic; ties broken by key)
   │  test/file ────┘
   ▼
memory entries (verified first) + git diff/log recency → warnings, omissions, provenance
```

- `repository/` — root/worktree detection, inventory, incremental SQLite index.
- `parsers/` — Python AST today; add e.g. `parsers/ts_parser.py` behind the same `ParseResult` shape.
- `graph/` — import/call edges; unknown dynamic targets kept as `uncertain`, never dropped.
- `retrieval/` — local BM25 + exact/test/file signals. Embeddings optional via `semantic_scores` injection.
- `context/` — budget-first compiler; never silently exceeds allocation; manifest is reproducible.
- `memory/` — `.race/memory.json` (versioned) + `memory.md` export; secrets refused; stale marking; atomic writes.
- `tasks/` — heuristic decomposition → dependency DAG → persisted `tasks.json`.
- `providers/` — OpenAI-compatible chat over stdlib `urllib`; retries, timeout, graceful tool degradation.
- `workspace/` — allow-list commands, path confinement, patch backup/restore, dirty-tree protection.
- `verification/` — syntax + ruff + pytest + optional mypy + diff inspection; concise errors; never claims pass w/o evidence.
- `evaluation/` — JSONL metrics + benchmark harness (race vs baseline, equal budgets).
- `integrations/mcp_server.py` — optional stdio JSON-RPC tools; CLI never depends on it.
