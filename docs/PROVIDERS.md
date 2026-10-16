# Providers — Ollama, LM Studio, OpenAI-compatible

RACE is provider-independent. `provider.kind` (`auto` by default) selects the
backend; `race init` and `race doctor` auto-detect what's running locally.

## Ollama (recommended for local coding)

1. Install from https://ollama.com, then:
   ```
   ollama serve
   ollama pull qwen2.5-coder:7b
   ```
2. `race init .` (or `race providers use ollama --model qwen2.5-coder:7b`)
3. `race doctor` should show Ollama reachable with your models.

RACE uses Ollama's OpenAI-compatible `/v1` API for chat and the native
`/api/tags` API for health + model listing. `model: "auto"` picks the first
installed model. No API key needed. Good coder models:
`qwen2.5-coder:7b` (balanced), `qwen2.5-coder:1.5b` (fastest),
`deepseek-coder-v2:16b` (stronger, needs more RAM).

## LM Studio

1. Download from https://lmstudio.ai, load a coder model.
2. Developer tab (left sidebar) → Start Server (default `http://localhost:1234`).
3. `race init .` (or `race providers use lmstudio`) then `race doctor`.

RACE uses LM Studio's OpenAI-compatible server (`/v1/chat/completions`,
`/v1/models`). `model: "auto"` uses whatever is loaded. If no model is
loaded, RACE tells you instead of failing cryptically.

## Other OpenAI-compatible servers

llama.cpp server, vLLM, hosted endpoints:

```
race providers use openai-compat --base-url https://your-host/v1 --model your-model
```

Set the key via the env var named in `provider.api_key_env` (default
`RACE_API_KEY`) — never in the config file. Local keyless servers work with
the variable unset.

## Behaviour notes

- Retries + timeouts, streaming supported, `tools` attempted once then dropped
  gracefully on endpoints without tool support.
- Without any reachable server, everything except `ask`/`run`/model steps works
  offline; model-dependent commands fail with setup instructions, never a bare
  connection error.
