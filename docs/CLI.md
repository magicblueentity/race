# CLI reference (`race`)

All commands support `--json` for machine-readable output (or `RACE_JSON=1`)
and stable exit codes (0 ok, 1 verification/no-result failure, 2 usage/policy error).

| Command | Purpose |
|---|---|
| `race init [PATH] [-p PROVIDER] [-m MODEL]` | Create `.race/config.json`, auto-detect Ollama/LM Studio |
| `race doctor` | Check tools, index, config, and model servers |
| `race providers list` | Show reachable servers + their models |
| `race providers status` | Health-check the configured provider |
| `race providers use KIND [-m MODEL] [--base-url U]` | Select ollama\|lmstudio\|openai-compat\|auto |
| `race ask QUESTION [-b N]` | Answer with compiled repo context (read-only) |
| `race run TASK [-b N] [--attempts N]` | Plan + execute: context → diff → patch → verify → repair |
| `race map [PATH]` | Roots, worktrees, languages, entry points, tests, configs |
| `race index [PATH] [--full]` | Incremental symbol index |
| `race search QUERY [-n]` | Hybrid search |
| `race symbol SYMBOL` | Symbol lookup |
| `race context TASK --budget N [--prompt]` | Budgeted manifest (+ optional prompt) |
| `race plan TASK` | Decompose + persist tasks |
| `race task [--list] [ID] [--set-status S]` | List / inspect / execute one task |
| `race verify [--full]` | Syntax + ruff + pytest + diff |
| `race memory show/search/add/prune/validate` | Project memory |
| `race status` | Git + index + tasks + memory + metrics + provider |
| `race config show` | Effective config |
| `race mcp` | Optional MCP server on stdio |
| `race benchmark` | Retrieval-only benchmark (offline) |

Non-interactive: `RACE_JSON=1 race status`, `race context "..." --json`.
