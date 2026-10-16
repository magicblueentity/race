"""Project-local persistent memory (versioned JSON + Markdown export)."""
from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from race.models import MemoryEntry

SECRET_PATTERNS = [r"sk-[A-Za-z0-9]{8,}", r"api[_-]?key\s*[:=]\s*\S+",
                   r"password\s*[:=]\s*\S+", r"secret\s*[:=]\s*\S+",
                   r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"ghp_[A-Za-z0-9]{10,}",
                   r"xox[bap]-[A-Za-z0-9-]+"]


def contains_secret(text: str) -> str | None:
    for pat in SECRET_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return pat
    return None


class MemoryStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.dir = self.root / ".race"
        self.path = self.dir / "memory.json"
        self.md_path = self.dir / "memory.md"

    def _load_raw(self) -> dict:
        if not self.path.exists():
            return {"version": 1, "entries": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, list):  # legacy
                return {"version": 1, "entries": data}
            return data
        except (json.JSONDecodeError, OSError):
            # recoverable: back up corrupt file, start fresh
            try:
                shutil.copy(self.path, self.path.with_suffix(".corrupt.bak"))
            except Exception:
                pass
            return {"version": 1, "entries": [], "recovered": True}

    def _save(self, data: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self.path)  # atomic; recoverable on failure
        self._export_md(data)

    def _export_md(self, data: dict) -> None:
        try:
            lines = ["# Project memory (auto-export, edit memory.json via CLI)", ""]
            for e in data.get("entries", []):
                lines.append(f"## [{e.get('status')}] {e.get('title')} ({e.get('category')})")
                lines.append(e.get("body", ""))
                lines.append("")
            self.md_path.write_text("\n".join(lines), encoding="utf-8")
        except OSError:
            pass

    def list(self, status: str | None = None) -> list[MemoryEntry]:
        data = self._load_raw()
        out = []
        for e in data.get("entries", []):
            try:
                me = MemoryEntry(**e)
            except Exception:
                continue
            if status and me.status != status:
                continue
            out.append(me)
        return sorted(out, key=lambda e: e.updated_at)

    def add(self, category: str, title: str, body: str,
            status: str = "verified", refs: list[str] | None = None,
            task_id: str | None = None) -> MemoryEntry:
        hit = contains_secret(title + "\n" + body)
        if hit:
            raise ValueError(f"refusing to store likely secret (pattern {hit!r})")
        data = self._load_raw()
        # growth protection
        from race.config import RaceConfig
        try:
            cfg = RaceConfig.load(self.root)
            max_e, max_b = cfg.memory_max_entries, cfg.memory_max_bytes
        except Exception:
            max_e, max_b = 500, 200_000
        if len(data.get("entries", [])) >= max_e:
            raise ValueError(f"memory full ({max_e} entries); run `memory prune` first")
        entry = MemoryEntry(id=uuid.uuid4().hex[:8], category=category, title=title,
                            body=body, status=status, refs=refs or [], task_id=task_id)  # type: ignore[arg-type]
        data["entries"].append(entry.model_dump())
        blob = json.dumps(data)
        if len(blob.encode()) > max_b:
            data["entries"].pop()
            raise ValueError("memory byte budget exceeded; run `memory prune` first")
        self._save(data)
        return entry

    def update_status(self, entry_id: str, status: str) -> MemoryEntry:
        data = self._load_raw()
        for e in data.get("entries", []):
            if e.get("id") == entry_id:
                e["status"] = status
                e["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._save(data)
                return MemoryEntry(**e)
        raise KeyError(f"memory entry {entry_id} not found")

    def search(self, query: str) -> list[MemoryEntry]:
        q = query.lower()
        return [e for e in self.list()
                if q in (e.title + " " + e.body + " " + e.category).lower()]

    def prune(self, keep_stale_days: int = 30) -> dict:
        """Drop stale entries; mark old hypotheses stale. Returns stats."""
        data = self._load_raw()
        before = len(data.get("entries", []))
        kept = [e for e in data.get("entries", []) if e.get("status") != "stale"]
        pruned = before - len(kept)
        data["entries"] = kept
        self._save(data)
        return {"before": before, "after": len(kept), "pruned": pruned}

    def validate(self) -> list[str]:
        problems = []
        for e in self.list():
            if contains_secret(e.title + "\n" + e.body):
                problems.append(f"{e.id}: contains possible secret")
            if not e.title or not e.body:
                problems.append(f"{e.id}: empty title/body")
        return problems
