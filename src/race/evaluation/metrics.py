"""Run metrics (JSONL, no secrets)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from race.models import MetricRecord


def metrics_path(root: str | Path) -> Path:
    return Path(root) / ".race" / "metrics.jsonl"


def record(root: str | Path, kind: str, task: str = "", data: dict[str, Any] | None = None) -> None:
    try:
        p = metrics_path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        rec = MetricRecord(kind=kind, task=task[:200], data=_scrub(data or {}))
        with open(p, "a", encoding="utf-8") as f:
            f.write(rec.model_dump_json() + "\n")
    except Exception:
        pass


def _scrub(data: dict) -> dict:
    out = {}
    for k, v in data.items():
        lk = k.lower()
        if any(s in lk for s in ("key", "secret", "token_", "password", "auth")) and k != "tokens_used":
            out[k] = "<redacted>"
        elif isinstance(v, str) and len(v) > 2000:
            out[k] = v[:2000] + "…"
        else:
            out[k] = v
    return out


def load(root: str | Path, kind: str | None = None) -> list[dict]:
    p = metrics_path(root)
    if not p.exists():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except Exception:
            continue
        if kind and r.get("kind") != kind:
            continue
        rows.append(r)
    return rows
