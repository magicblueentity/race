"""Dependency-aware task decomposition and persistence."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from race.config import RaceConfig
from race.models import TaskRecord, TaskStatus
from race.retrieval.search import extract_terms


def tasks_path(root: str | Path) -> Path:
    return Path(root) / ".race" / "tasks.json"


def load_tasks(root: str | Path) -> list[TaskRecord]:
    p = tasks_path(root)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    out = []
    for e in data if isinstance(data, list) else data.get("tasks", []):
        try:
            out.append(TaskRecord(**e))
        except Exception:
            continue
    return out


def save_tasks(root: str | Path, tasks: list[TaskRecord]) -> None:
    p = tasks_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps([t.model_dump() for t in tasks], indent=2), encoding="utf-8")
    tmp.replace(p)


def _split_objective(text: str) -> list[str]:
    """Split on numbered/bulleted steps or 'then/and then' clauses."""
    parts = re.split(r"\n?\s*(?:\d+[.)]\s+|[-*]\s+)", text.strip())
    parts = [p.strip(" .") for p in parts if p.strip()]
    if len(parts) > 1:
        return parts
    clauses = re.split(r"\s+(?:and then|then|after that|also)\s+", text.strip(), flags=re.I)
    return [c.strip(" .") for c in clauses if c.strip()] or [text.strip()]


def decompose(root: str | Path, request: str, cfg: RaceConfig | None = None) -> list[TaskRecord]:
    """Heuristic decomposition: one subtask per step/file-cluster; single task when atomic."""
    from race.repository.indexer import load_records
    terms = extract_terms(request)
    steps = _split_objective(request)
    files, symbols = load_records(root)
    by_file_terms = terms["files"]
    tasks: list[TaskRecord] = []
    prev_id: str | None = None
    # If single short request mentioning <=2 files and no steps -> one task.
    if len(steps) <= 1 and len(by_file_terms) <= 2 and len(request) < 400:
        steps = [request.strip()]
    known_names = {s.name for s in symbols} | {s.qualified_name for s in symbols}
    known_shorts = {s.qualified_name.split(".")[-1] for s in symbols}
    for _i, step in enumerate(steps[:12]):  # cap fan-out; avoid excessive coordination
        st = extract_terms(step)
        # keep only bare words that resolve to a known symbol; dotted paths kept as-is
        linked = sorted({b for b in st["bare"] if b in known_names or b in known_shorts}
                        | set(st["symbols"]))
        tid = f"T-{uuid.uuid4().hex[:6].upper()}"
        rec = TaskRecord(
            id=tid,
            objective=step[:500],
            acceptance=[f"step outcome for: {step[:80]}", "verification passes"],
            files=sorted(set(st["files"]) | (set(by_file_terms) if len(steps) == 1 else set())),
            symbols=linked[:15],
            requires=[prev_id] if prev_id else [],
            tests=[f.path for f in files if f.is_test][:5],
            expected_output="patched files + passing verification",
            status=TaskStatus.PENDING,
        )
        # ambiguous? flag conservative assumption
        if len(step.split()) < 4:
            rec.notes = "assumption: interpreted terse request literally; confirm scope before coding"
        tasks.append(rec)
        prev_id = tid
    return tasks


def mark(root: str | Path, task_id: str, status: str, verification: dict | None = None) -> TaskRecord:
    tasks = load_tasks(root)
    for t in tasks:
        if t.id == task_id:
            t.status = TaskStatus(status)
            t.updated_at = datetime.now(timezone.utc).isoformat()
            if verification is not None:
                t.verification = verification
            save_tasks(root, tasks)
            return t
    raise KeyError(f"task {task_id} not found")


def ready_tasks(tasks: list[TaskRecord]) -> list[TaskRecord]:
    done = {t.id for t in tasks if t.status == TaskStatus.DONE}
    return [t for t in tasks
            if t.status in (TaskStatus.PENDING, TaskStatus.READY)
            and all(d in done for d in t.requires)]


def topo_order(tasks: list[TaskRecord]) -> list[TaskRecord]:
    """Topological order; raises on cycles."""
    by_id = {t.id: t for t in tasks}
    visited: dict[str, int] = {}
    order: list[TaskRecord] = []

    def dfs(tid: str, stack: list[str]) -> None:
        state = visited.get(tid, 0)
        if state == 2:
            return
        if state == 1:
            raise ValueError(f"task cycle: {' -> '.join([*stack, tid])}")
        visited[tid] = 1
        t = by_id.get(tid)
        if t:
            for d in t.requires:
                dfs(d, [*stack, tid])
            order.append(t)
        visited[tid] = 2

    for t in tasks:
        dfs(t.id, [])
    return order
