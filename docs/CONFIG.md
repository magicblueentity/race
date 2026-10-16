# Configuration

`.race/config.json` (created by `init`, editable). Secrets are **never** stored here —
the API key comes from the env var named in `provider.api_key_env`.

Key fields: `ignore_dirs`, `ignore_globs`, `budget.{total,reserved_response,reserved_tools,reserved_instructions}`,
`retrieval.{bm25,symbol_exact,graph,test,recency,semantic,redundancy_penalty}`,
`provider.{base_url,model,api_key_env,timeout_s,max_retries,context_limit}`,
`verify.{allow_pytest,allow_ruff,allow_mypy,max_repair_attempts,pytest_args}`,
`allowed_commands`, `require_approval_for`, `memory_max_entries`, `memory_max_bytes`.

Tokenizer: model-specific via `tiktoken` when installed, else conservative chars/4 fallback.
Budget math: `for_retrieval = total − reserved_*`; the compiler never exceeds it.
