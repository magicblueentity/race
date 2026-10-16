"""Ollama provider — local models via Ollama (https://ollama.com).

Uses Ollama's OpenAI-compatible ``/v1/chat/completions`` for generation and
its native ``/api/*`` endpoints for health checks and model listing.
No API key is needed for a default local install.
"""
from __future__ import annotations

import json
import urllib.request

from race.providers.openai_compat import OpenAICompatibleProvider

DEFAULT_BASE_URL = "http://localhost:11434/v1"
DEFAULT_API_URL = "http://localhost:11434"
SUGGESTED_MODELS = ["qwen2.5-coder:7b", "qwen2.5-coder:1.5b", "codellama:7b", "deepseek-coder-v2:16b"]


def _get_json(url: str, timeout_s: float = 3.0) -> dict | None:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:
        return None


def ollama_health(api_url: str = DEFAULT_API_URL, timeout_s: float = 3.0) -> dict:
    """Check whether Ollama is reachable. Never raises."""
    data = _get_json(api_url.rstrip("/") + "/api/tags", timeout_s)
    if data is None:
        return {"ok": False, "models": [],
                "hint": "start Ollama (`ollama serve`) and pull a model, e.g. `ollama pull qwen2.5-coder:7b`"}
    models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
    out: dict = {"ok": True, "models": sorted(models)}
    if not models:
        out["hint"] = f"no models installed; e.g. `ollama pull {SUGGESTED_MODELS[0]}`"
    return out


class OllamaProvider(OpenAICompatibleProvider):
    """Chat via Ollama's OpenAI-compatible endpoint.

    ``model="auto"`` resolves to the first installed model at call time.
    """

    kind = "ollama"

    def __init__(self, model: str = "auto", base_url: str = DEFAULT_BASE_URL,
                 api_url: str = DEFAULT_API_URL, timeout_s: float = 120.0,
                 max_retries: int = 1) -> None:
        super().__init__(base_url=base_url, model=model, api_key=None,
                         timeout_s=timeout_s, max_retries=max_retries)
        self.name = f"ollama:{model}"
        self.api_url = api_url.rstrip("/")

    def list_models(self) -> list[str]:
        return ollama_health(self.api_url, timeout_s=5.0).get("models", [])

    def resolve_model(self) -> str:
        if self.model and self.model != "auto":
            return self.model
        models = self.list_models()
        if not models:
            from race.providers.openai_compat import ProviderError
            raise ProviderError(
                "Ollama is reachable but has no models installed. "
                f"Run e.g. `ollama pull {SUGGESTED_MODELS[0]}`, then retry.")
        return models[0]

    def chat(self, messages, **kw):
        if not self.model or self.model == "auto":
            self.model = self.resolve_model()
            self.name = f"ollama:{self.model}"
        try:
            return super().chat(messages, **kw)
        except Exception as exc:
            from race.providers.openai_compat import ProviderError
            raise ProviderError(
                f"Ollama chat failed (model={self.model!r}): {exc}. "
                f"Is the model pulled? Try `ollama pull {self.model}`.") from exc
