"""Provider-agnostic model adapter layer."""
from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass
class ChatResult:
    text: str
    provider_tokens: int | None = None
    latency_s: float = 0.0
    raw: dict | None = None


class ProviderError(RuntimeError):
    pass


class BaseProvider:
    name = "base"

    def chat(self, messages: list[dict[str, str]], **kw: Any) -> ChatResult:
        raise NotImplementedError

    def supports_tools(self) -> bool:
        return False

    def supports_streaming(self) -> bool:
        return False


class OpenAICompatibleProvider(BaseProvider):
    """Works with any OpenAI-compatible chat-completions endpoint
    (llama.cpp server, Ollama, vLLM, LM Studio, OpenAI, ...).

    Auth via environment variable named in config (never hardcoded).
    """

    def __init__(self, base_url: str, model: str, api_key: str | None = None,
                 timeout_s: float = 60.0, max_retries: int = 2) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.name = f"openai-compat:{model}"

    def supports_tools(self) -> bool:
        return True  # attempted; degraded gracefully on 400

    def supports_streaming(self) -> bool:
        return True

    def chat(self, messages: list[dict[str, str]], tools: list | None = None,
             stream: bool = False, **kw: Any) -> ChatResult:
        url = self.base_url + "/chat/completions"
        payload: dict[str, Any] = {"model": self.model, "messages": messages}
        if tools:
            payload["tools"] = tools
        if stream:
            payload["stream"] = True
        payload.update(kw)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                t0 = time.time()
                req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                             headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:  # noqa: S310
                    body = resp.read().decode("utf-8", "replace")
                data = json.loads(body)
                if stream:
                    text = _parse_stream(body)
                else:
                    text = data["choices"][0]["message"].get("content", "") or ""
                    # degrade: provider without tool support returns 400 earlier;
                    # if tools unsupported the call raises and we retry without.
                usage = (data.get("usage") or {}).get("total_tokens")
                return ChatResult(text=text, provider_tokens=usage,
                                  latency_s=time.time() - t0, raw=data)
            except Exception as exc:
                last = exc
                msg = str(exc)
                # graceful degradation: retry once without tools on 400
                if tools and ("400" in msg or "tools" in msg.lower()) and attempt == 0:
                    tools = None
                    payload.pop("tools", None)
                    continue
                if attempt < self.max_retries:
                    time.sleep(0.5 * (attempt + 1))
                    continue
        raise ProviderError(f"chat failed after {self.max_retries + 1} attempts: {last}")


def _parse_stream(body: str) -> str:
    out: list[str] = []
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            chunk = line[5:].strip()
            if chunk == "[DONE]":
                break
            try:
                d = json.loads(chunk)
                delta = d["choices"][0].get("delta", {}).get("content", "")
                out.append(delta)
            except Exception:
                continue
    return "".join(out)


def make_provider(cfg, api_key: str | None = None) -> OpenAICompatibleProvider:
    import os
    key = api_key if api_key is not None else os.environ.get(cfg.provider.api_key_env)
    return OpenAICompatibleProvider(
        base_url=cfg.provider.base_url, model=cfg.provider.model,
        api_key=key, timeout_s=cfg.provider.timeout_s, max_retries=cfg.provider.max_retries)
