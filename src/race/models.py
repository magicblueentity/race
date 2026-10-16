"""Shared validated data models."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class SymbolKind(str, Enum):
    FUNCTION = "function"
    CLASS = "class"
    METHOD = "method"
    IMPORT = "import"
    VARIABLE = "variable"
    CONSTANT = "constant"


class Symbol(BaseModel):
    name: str
    qualified_name: str
    kind: str
    file: str  # repo-relative posix path
    lineno: int
    end_lineno: int = 0
    signature: str = ""
    docstring: str = ""
    calls: list[str] = Field(default_factory=list)
    certainty: Literal["known", "inferred", "uncertain"] = "known"


class FileRecord(BaseModel):
    path: str
    language: str = "unknown"
    size_bytes: int = 0
    sha256: str = ""
    symbols: list[Symbol] = Field(default_factory=list)
    imports: list[str] = Field(default_factory=list)
    parse_error: str | None = None
    is_test: bool = False
    is_config: bool = False
    is_entrypoint: bool = False


class Edge(BaseModel):
    src: str  # qualified symbol name or file
    dst: str
    kind: Literal["imports", "calls", "defines", "tests", "uncertain"] = "calls"
    certainty: Literal["known", "inferred", "uncertain"] = "known"


class RankedCandidate(BaseModel):
    key: str  # e.g. "path/to/file.py::symbol" or "path/to/file.py"
    file: str
    symbol: str | None = None
    kind: str = "snippet"
    score: float = 0.0
    score_parts: dict[str, float] = Field(default_factory=dict)
    tokens: int = 0
    provenance: str = ""
    reason: str = ""
    certainty: str = "known"
    text: str = ""


class ContextManifest(BaseModel):
    task: str
    budget_total: int
    budget_for_retrieval: int
    tokens_used: int = 0
    tokens_reserved: int = 0
    items: list[RankedCandidate] = Field(default_factory=list)
    omitted: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    config_hash: str = ""
    repo_state: str = ""
    created_at: str = Field(default_factory=utcnow)
    deterministic_seed: int = 42


class TaskStatus(str, Enum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    VERIFYING = "verifying"
    DONE = "done"
    FAILED = "failed"
    BLOCKED = "blocked"


class TaskRecord(BaseModel):
    id: str
    objective: str
    acceptance: list[str] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)
    symbols: list[str] = Field(default_factory=list)
    requires: list[str] = Field(default_factory=list)  # dependency task ids
    tests: list[str] = Field(default_factory=list)
    expected_output: str = ""
    status: TaskStatus = TaskStatus.PENDING
    verification: dict[str, Any] = Field(default_factory=dict)
    attempts: int = 0
    notes: str = ""
    created_at: str = Field(default_factory=utcnow)
    updated_at: str = Field(default_factory=utcnow)


class MemoryEntry(BaseModel):
    id: str
    category: str  # decision|convention|contract|bug|fix|note|test-cmd|failure
    title: str
    body: str
    status: Literal["verified", "hypothesis", "stale"] = "verified"
    refs: list[str] = Field(default_factory=list)
    task_id: str | None = None
    created_at: str = Field(default_factory=utcnow)
    updated_at: str = Field(default_factory=utcnow)


class VerificationResult(BaseModel):
    ok: bool
    checks: list[dict[str, Any]] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    summary: str = ""
    duration_s: float = 0.0


class MetricRecord(BaseModel):
    ts: str = Field(default_factory=utcnow)
    kind: str
    task: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
