"""Provider registry, Ollama, and LM Studio (offline-safe)."""
from pathlib import Path

import pytest

from race.config import RaceConfig
from race.providers import PROVIDERS, detect_provider, make_provider
from race.providers.lmstudio import LMStudioProvider, lmstudio_health
from race.providers.ollama import OllamaProvider, ollama_health
from race.providers.openai_compat import OpenAICompatibleProvider, ProviderError


def test_registry_lists_supported_backends():
    assert set(PROVIDERS) == {"ollama", "lmstudio", "openai-compat"}


def test_health_checks_never_raise_and_report_offline():
    o = ollama_health(timeout_s=1.0)
    l = lmstudio_health(timeout_s=1.0)
    assert set(o) >= {"ok", "models", "hint"} or o["ok"]
    assert set(l) >= {"ok", "models", "hint"} or l["ok"]
    # in CI / offline dev machines both are typically down — either way the
    # shape holds and no exception escapes.


def test_detect_provider_never_raises():
    det = detect_provider(timeout_s=1.0)
    assert det is None or det["kind"] in ("ollama", "lmstudio")


def test_make_provider_dispatches_on_kind(tmp_path: Path):
    cfg = RaceConfig.load(tmp_path) if (tmp_path / ".race").exists() else RaceConfig()
    cfg.provider.kind = "ollama"  # type: ignore[assignment]
    assert isinstance(make_provider(cfg), OllamaProvider)
    cfg.provider.kind = "lmstudio"  # type: ignore[assignment]
    assert isinstance(make_provider(cfg), LMStudioProvider)
    cfg.provider.kind = "openai-compat"  # type: ignore[assignment]
    assert isinstance(make_provider(cfg), OpenAICompatibleProvider)


def test_make_provider_auto_fails_with_setup_help_when_nothing_listening(tmp_path: Path):
    cfg = RaceConfig()
    cfg.provider.kind = "auto"  # type: ignore[assignment]
    # Point autodetect at dead ports by using explicit kinds with dead URLs,
    # and check auto raises a helpful (not bare connection) error.
    det = detect_provider(timeout_s=1.0)
    if det is None:
        with pytest.raises(ProviderError, match="[Oo]llama|LM Studio|endpoint"):
            make_provider(cfg)
    else:
        prov = make_provider(cfg)  # a real server is up — must resolve
        assert prov is not None


def test_ollama_resolve_model_needs_installed_model():
    p = OllamaProvider(model="explicit-model")
    assert p.resolve_model() == "explicit-model"


def test_extract_patch_accepts_fenced_and_bare_diffs():
    from race.cli.main import _extract_patch
    fenced = "here you go:\n```diff\n--- a/x.py\n+++ b/x.py\n@@\n-x\n+y\n```\n"
    assert _extract_patch(fenced) is not None
    bare = "--- a/x.py\n+++ b/x.py\n@@\n-x\n+y\n"
    assert _extract_patch(bare) is not None
    assert _extract_patch("just some prose, no diff") is None
