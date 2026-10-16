"""Central configuration for RACE.

Config lives in ``<project>/.race/config.json``. All secrets come from
environment variables — never from the config file.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

DEFAULT_IGNORE_DIRS = {
    ".git", "__pycache__", ".venv", "venv", ".tox", "node_modules",
    "dist", "build", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "target", ".idea", ".vscode", "site-packages", ".hg", ".svn",
    "coverage", ".coverage", "*.egg-info",
}
DEFAULT_IGNORE_SUFFIXES = {".pyc", ".pyo", ".so", ".o", ".class"}


class TokenBudget(BaseModel):
    """Token allocation for one context-compilation run."""

    total: int = Field(default=8000, gt=0)
    reserved_response: int = Field(default=1500, ge=0)
    reserved_tools: int = Field(default=1000, ge=0)
    reserved_instructions: int = Field(default=500, ge=0)

    @property
    def for_retrieval(self) -> int:
        return max(0, self.total - self.reserved_response - self.reserved_tools - self.reserved_instructions)


class RetrievalWeights(BaseModel):
    bm25: float = 1.0
    symbol_exact: float = 3.0
    graph: float = 1.5
    test: float = 0.8
    recency: float = 0.3
    semantic: float = 1.0
    redundancy_penalty: float = 0.6


class ProviderConfig(BaseModel):
    name: str = "default"
    kind: Literal["auto", "ollama", "lmstudio", "openai-compat"] = "auto"
    base_url: str = "http://localhost:11434/v1"
    model: str = "auto"
    api_key_env: str = "RACE_API_KEY"
    timeout_s: float = 60.0
    max_retries: int = 2
    context_limit: int = 8192


class VerifyConfig(BaseModel):
    allow_pytest: bool = True
    allow_ruff: bool = True
    allow_mypy: bool = False
    max_repair_attempts: int = 2
    pytest_args: list[str] = Field(default_factory=lambda: ["-x", "-q"])
    extra_commands: list[str] = Field(default_factory=list)


class RaceConfig(BaseModel):
    project_root: str = "."
    ignore_dirs: list[str] = Field(default_factory=lambda: sorted(DEFAULT_IGNORE_DIRS))
    ignore_globs: list[str] = Field(default_factory=list)
    budget: TokenBudget = Field(default_factory=TokenBudget)
    retrieval: RetrievalWeights = Field(default_factory=RetrievalWeights)
    provider: ProviderConfig = Field(default_factory=ProviderConfig)
    verify: VerifyConfig = Field(default_factory=VerifyConfig)
    allowed_commands: list[str] = Field(
        default_factory=lambda: ["pytest", "python -m pytest", "ruff", "python -m py_compile", "python", "mypy"]
    )
    require_approval_for: list[str] = Field(
        default_factory=lambda: ["rm ", "git push", "git reset --hard", "curl", "wget", "ssh"]
    )
    memory_max_entries: int = 500
    memory_max_bytes: int = 200_000

    @classmethod
    def race_dir(cls, root: str | Path) -> Path:
        return Path(root) / ".race"

    @classmethod
    def load(cls, root: str | Path = ".") -> RaceConfig:
        """Load config from ``<root>/.race/config.json``; fall back to defaults."""
        root_p = Path(root)
        cfg_path = root_p / ".race" / "config.json"
        data: dict[str, Any] = {}
        if cfg_path.exists():
            try:
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as exc:
                raise ValueError(f"Malformed config at {cfg_path}: {exc}") from exc
        data.setdefault("project_root", str(root_p))
        try:
            return cls(**data)
        except Exception as exc:
            raise ValueError(f"Invalid config at {cfg_path}: {exc}") from exc

    def save(self, root: str | Path = ".") -> Path:
        path = Path(root) / ".race" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2), encoding="utf-8")
        return path

    def api_key(self) -> str | None:
        """API key always comes from the environment, never the config file."""
        return os.environ.get(self.provider.api_key_env)
