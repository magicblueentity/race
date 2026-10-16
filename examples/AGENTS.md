# Agent workflow examples

## A. RACE drives, local model codes (recommended)

```powershell
race init .          # auto-detects Ollama / LM Studio
race doctor          # confirm the model server is reachable
race run "fix crash on empty input in format_name"
```

`run` plans, compiles budgeted context, gets a unified diff from the model,
applies it safely, verifies, retries on failure, and records the verified fix
in project memory.

## B. Ask without changing files

```powershell
race ask "where is input validation handled?" --budget 4000
```

## C. Bring your own agent + local endpoint

```powershell
race init .
race index .
$ctx = race context "fix crash on empty input in format_name" --budget 4000 --json
# feed $ctx (manifest) to your agent; agent returns unified diff -> save as fix.patch
# apply safely:
#   python -c "from race.workspace.safe import apply_unified_patch, patch_files; ..."
race verify
```

## D. Fully scripted (non-interactive)

```powershell
$env:RACE_JSON="1"
race plan "1. reproduce bug 2. fix 3. add regression test"
race task --list
race run "reproduce the bug, fix it, add a regression test"
```

## E. MCP (optional)

```
race mcp   # stdio JSON-RPC: repo.search, repo.symbol, context.compile, task.status, verify.run
```
