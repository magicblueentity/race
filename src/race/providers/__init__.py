"""Provider registry: Ollama, LM Studio, and generic OpenAI-compatible servers.

``kind="auto"`` (the default) probes the well-known local endpoints and uses
whatever answers first, so ``race`` just works out of the box.
"""
from __future__ import annotations

from race.providers.lmstudio import DEFAULT_BASE_URL as LMSTUDIO_URL
from race.providers.lmstudio import LMStudioProvider, lmstudio_health
from race.providers.ollama import DEFAULT_API_URL as OLLAMA_API_URL
from race.providers.ollama import DEFAULT_BASE_URL as OLLAMA_URL
from race.providers.ollama import OllamaProvider, ollama_health
from race.providers.openai_compat import OpenAICompatibleProvider, ProviderError

PROVIDERS: dict[str, str] = {
    "ollama": "Local Ollama server (default http://localhost:11434)",
    "lmstudio": "Local LM Studio server (default http://localhost:1234)",
    "openai-compat": "Any OpenAI-compatible /chat/completions endpoint",
}

__all__ = ["PROVIDERS", "ProviderError", "detect_provider", "make_provider",
           "OllamaProvider", "LMStudioProvider", "OpenAICompatibleProvider"]


def detect_provider(timeout_s: float = 2.0) -> dict | None:
    """Probe well-known local servers. Returns provider info or None. Never raises."""
    try:
        h = ollama_health(OLLAMA_API_URL, timeout_s)
        if h.get("ok"):
            return {"kind": "ollama", "base_url": OLLAMA_URL, "models": h.get("models", []),
                    "hint": h.get("hint", "")}
    except Exception:
        pass
    try:
        h = lmstudio_health(LMSTUDIO_URL, timeout_s)
        if h.get("ok"):
            return {"kind": "lmstudio", "base_url": LMSTUDIO_URL, "models": h.get("models", []),
                    "hint": h.get("hint", "")}
    except Exception:
        pass
    return None


def make_provider(cfg, api_key: str | None = None):
    """Build the configured provider, resolving ``kind="auto"`` and ``model="auto"``.

    Raises ProviderError with actionable setup instructions when no usable
    server/model is available — never a bare connection error.
    """
    import os

    kind = (cfg.provider.kind or "auto").lower()
    base_url = cfg.provider.base_url
    model = cfg.provider.model or "auto"
    if kind == "auto":
        det = detect_provider()
        if det is None:
            raise ProviderError(
                "No local model server found and no endpoint configured. "
                "Start Ollama (`ollama serve` + `ollama pull qwen2.5-coder:7b`) or "
                "LM Studio (Developer tab -> Start Server), or point "
                "`provider.base_url` at an OpenAI-compatible endpoint "
                "(`race providers list`, `race doctor`).")
        kind = det["kind"]
        if base_url in (OLLAMA_URL, LMSTUDIO_URL, "http://localhost:11434/v1"):
            base_url = det["base_url"]  # adopt detected default unless customised
        if model == "auto" and det.get("models"):
            model = det["models"][0]
    if kind == "ollama":
        # Native Ollama API lives one level above the /v1 OpenAI-compat prefix.
        api_url = base_url[:-3] if base_url.endswith("/v1") else OLLAMA_API_URL
        return OllamaProvider(model=model, base_url=base_url, api_url=api_url,
                              timeout_s=cfg.provider.timeout_s, max_retries=cfg.provider.max_retries)
    if kind == "lmstudio":
        return LMStudioProvider(model=model, base_url=base_url,
                                timeout_s=cfg.provider.timeout_s, max_retries=cfg.provider.max_retries)
    key = api_key if api_key is not None else os.environ.get(cfg.provider.api_key_env)
    return OpenAICompatibleProvider(base_url=base_url, model=model if model != "auto" else "default",
                                    api_key=key, timeout_s=cfg.provider.timeout_s,
                                    max_retries=cfg.provider.max_retries)
