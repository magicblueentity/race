"""Stable Python API for RACE services."""
from __future__ import annotations

from pathlib import Path

from race.config import RaceConfig
from race.context.compiler import compile_context, render_prompt
from race.memory.store import MemoryStore
from race.providers import (
    LMStudioProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    detect_provider,
    make_provider,
)
from race.repository.indexer import index_repository, lookup_symbol
from race.retrieval.search import search
from race.tasks.engine import decompose, load_tasks, mark, ready_tasks, save_tasks, topo_order
from race.verification.runner import verify
from race.workspace.safe import apply_unified_patch, git_status, patch_files, run_command

__all__ = ["init_project", "index", "search", "lookup_symbol", "compile_context",
           "render_prompt", "decompose", "load_tasks", "mark", "ready_tasks",
           "save_tasks", "topo_order", "verify", "apply_unified_patch", "patch_files",
           "git_status", "run_command", "MemoryStore", "RaceConfig",
           "make_provider", "detect_provider", "OllamaProvider", "LMStudioProvider",
           "OpenAICompatibleProvider"]


def init_project(path: str | Path = ".") -> Path:
    root = Path(path).resolve()
    (root / ".race").mkdir(parents=True, exist_ok=True)
    cfg = RaceConfig(project_root=str(root))
    return cfg.save(root)


def index(path: str | Path = ".", full: bool = False) -> dict:
    from race.repository import discovery as disc
    root = disc.find_repo_root(path)
    return index_repository(root, full=full)
