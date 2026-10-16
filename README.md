# RACE — context-efficient coding for small models

**Principle: the agent should not need the whole codebase. RACE provides
exactly the needed information, in the right order, within a strict token budget.**

RACE indexes a repository (AST symbols + dependency graph + BM25 search),
compiles a *task-specific context package* under a hard token budget with a
reproducible manifest, keeps persistent project memory, decomposes work into
verifiable tasks, and verifies every change. It talks to **Ollama** and
**LM Studio** out of the box (plus any OpenAI-compatible server) — and
indexing, search, context preview, planning, memory, and verification all work
**offline with no model at all**.

## Install

Requires Python 3.10+ (3.12 recommended).

```powershell
pip install -e .
race --help
```

With test tools: `pip install -e ".[test]"`.

## Quick start (no model needed)

```powershell
race init .
race index .
race map .
race search "greeting format"
race symbol format_name
race context "fix greeting to handle empty names" --budget 4000
race plan "1. fix greeting 2. add regression test"
race task --list
race verify
race status
```

## Using a local model: Ollama or LM Studio

1. Start Ollama (`ollama serve`, plus e.g. `ollama pull qwen2.5-coder:7b`)
   or LM Studio (Developer tab → Start Server, load a model).
2. `race init .` auto-detects the server. Check with `race doctor`.
3. Then just:

```powershell
race ask "where is input validation handled?"
race run "fix greeting to handle empty names"
```

`race run` plans the work, compiles budgeted context per task, asks the model
for a unified diff, applies it safely, verifies, and retries on failure —
updating task status and project memory from verified results only.

For other servers: `race providers use openai-compat --base-url https://...`
with the key in `RACE_API_KEY` (never in the config file).

See `docs/` for architecture, CLI reference, configuration, providers,
security model, and benchmarks. See `examples/` for agent workflows.
