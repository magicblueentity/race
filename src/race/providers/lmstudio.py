"""LM Studio provider — local models via LM Studio (https://lmstudio.ai).

Talks to LM Studio's OpenAI-compatible server (default
``http://localhost:1234/v1``) for generation and model listing.
Start the server in LM Studio (Developer tab -> Start Server) and load a
model first. No API key is needed locally.
"""
from __future__ import annotations

import json
import urllib.request

from race.providers.openai_compat import OpenAICompatibleProvider

DEFAULT_BASE_URL = "http://localhost:1234/v1"


def _get_json(url: str, timeout_s: float = 3.0) -> dict | None:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:
        return None


def lmstudio_health(base_url: str = DEFAULT_BASE_URL, timeout_s: float = 3.0) -> dict:
    """Check whether LM Studio's server is reachable. Never raises."""
    data = _get_json(base_url.rstrip("/") + "/models", timeout_s)
    if data is None:
        return {"ok": False, "models": [],
                "hint": "in LM Studio: Developer tab -> Start Server (default port 1234), then load a model"}
    models = sorted(d.get("id", "") for d in data.get("data", []) if d.get("id"))
    out: dict = {"ok": True, "models": models}
    if not models:
        out["hint"] = "server is up but no model is loaded; load one in LM Studio first"
    return out


class LMStudioProvider(OpenAICompatibleProvider):
    """Chat via LM Studio's OpenAI-compatible endpoint.

    ``model="auto"`` resolves to the currently loaded model at call time.
    """

    kind = "lmstudio"

    def __init__(self, model: str = "auto", base_url: str = DEFAULT_BASE_URL,
                 timeout_s: float = 120.0, max_retries: int = 1) -> None:
        super().__init__(base_url=base_url, model=model, api_key=None,
                         timeout_s=timeout_s, max_retries=max_retries)
        self.name = f"lmstudio:{model}"

    def list_models(self) -> list[str]:
        return lmstudio_health(self.base_url, timeout_s=5.0).get("models", [])

    def resolve_model(self) -> str:
        if self.model and self.model != "auto":
            return self.model
        models = self.list_models()
        if not models:
            from race.providers.openai_compat import ProviderError
            raise ProviderError(
                "LM Studio server is reachable but no model is loaded. "
                "Load a model in LM Studio first, then retry.")
        return models[0]

    def chat(self, messages, **kw):
        if not self.model or self.model == "auto":
            self.model = self.resolve_model()
            self.name = f"lmstudio:{self.model}"
        try:
            return super().chat(messages, **kw)
        except Exception as exc:
            from race.providers.openai_compat import ProviderError
            raise ProviderError(
                f"LM Studio chat failed (model={self.model!r}): {exc}. "
                "Is the server running with a model loaded?") from exc
