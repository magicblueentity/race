"""Token counting abstraction.

Uses tiktoken when installed *and* requested; otherwise a conservative
fallback estimator (chars/4, min 1 per non-empty string). Never fails.
"""
from __future__ import annotations


class TokenCounter:
    def __init__(self, model: str = "gpt-3.5-turbo") -> None:
        self.model = model
        self._enc = None
        self.backend = "fallback"
        try:
            import tiktoken  # type: ignore

            try:
                self._enc = tiktoken.encoding_for_model(model)
            except Exception:
                self._enc = tiktoken.get_encoding("cl100k_base")
            self.backend = "tiktoken"
        except Exception:
            self._enc = None

    def count(self, text: str) -> int:
        if not text:
            return 0
        if self._enc is not None:
            try:
                return len(self._enc.encode(text))
            except Exception:
                pass
        # Conservative fallback: ~4 chars per token, rounded up.
        return max(1, (len(text) + 3) // 4)

    def truncate(self, text: str, max_tokens: int) -> str:
        if self.count(text) <= max_tokens:
            return text
        if self._enc is not None:
            try:
                ids = self._enc.encode(text)[:max_tokens]
                return self._enc.decode(ids)
            except Exception:
                pass
        approx_chars = max_tokens * 4
        return text[:approx_chars]
