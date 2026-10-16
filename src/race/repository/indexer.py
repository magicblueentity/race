"""Incremental SQLite index of repository symbols."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path

from race.config import RaceConfig
from race.models import FileRecord, Symbol
from race.parsers.python_parser import parse_python_source
from race.repository import discovery as disc

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
  path TEXT PRIMARY KEY, language TEXT, size_bytes INTEGER, sha256 TEXT,
  imports TEXT, parse_error TEXT, is_test INTEGER, is_config INTEGER,
  is_entrypoint INTEGER, mtime REAL
);
CREATE TABLE IF NOT EXISTS symbols(
  qualified_name TEXT, file TEXT, name TEXT, kind TEXT, lineno INTEGER,
  end_lineno INTEGER, signature TEXT, docstring TEXT, calls TEXT, certainty TEXT,
  PRIMARY KEY (qualified_name, file)
);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file);
"""


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def db_path(root: str | Path) -> Path:
    return Path(root) / ".race" / "index.db"


def _connect(root: str | Path) -> sqlite3.Connection:
    p = db_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p))
    con.executescript(SCHEMA)
    return con


def index_repository(root: str | Path = ".", cfg: RaceConfig | None = None,
                     full: bool = False) -> dict:
    """Index (or incrementally re-index) the repository.

    Only files whose sha256 changed are re-parsed. Returns stats.
    """
    from race.config import RaceConfig as RC
    root_p = disc.find_repo_root(root)
    cfg = cfg or RC.load(root_p)
    files = disc.iter_repo_files(root_p, cfg)
    con = _connect(root_p)
    try:
        cur = con.cursor()
        if full:
            cur.execute("DELETE FROM symbols")
            cur.execute("DELETE FROM files")
        known = {r[0]: r[1] for r in cur.execute("SELECT path, sha256 FROM files")}
        indexed = updated = skipped = errors = 0
        for rel in files:
            full_p = root_p / rel
            try:
                digest = sha256_of(full_p)
            except OSError:
                continue
            if rel in known and known[rel] == digest and not full:
                skipped += 1
                continue
            try:
                text = full_p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            lang = disc.detect_language(rel)
            is_test, is_config, is_entry = disc.classify_file(rel)
            # entrypoint heuristic: __main__ guard
            if lang == "python" and "__name__" in text and "__main__" in text:
                is_entry = True
            symbols: list[Symbol] = []
            imports: list[str] = []
            parse_error = None
            if lang == "python":
                res = parse_python_source(text)
                imports = res.imports
                parse_error = res.error
                if parse_error:
                    errors += 1
                for s in res.symbols:
                    symbols.append(Symbol(
                        name=s.name, qualified_name=s.qualified_name, kind=s.kind,
                        file=rel, lineno=s.lineno, end_lineno=s.end_lineno,
                        signature=s.signature, docstring=s.docstring,
                        calls=s.calls, certainty=s.certainty))  # type: ignore[arg-type]
            cur.execute(
                "INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?,?,?)",
                (rel, lang, full_p.stat().st_size if full_p.exists() else 0, digest,
                 json.dumps(imports), parse_error, int(is_test), int(is_config),
                 int(is_entry), time.time()))
            cur.execute("DELETE FROM symbols WHERE file=?", (rel,))
            for s in symbols:
                cur.execute(
                    "INSERT OR REPLACE INTO symbols VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (s.qualified_name, s.file, s.name, s.kind, s.lineno, s.end_lineno,
                     s.signature, s.docstring, json.dumps(s.calls), s.certainty))
            indexed += 1
            if rel not in known or known.get(rel) != digest:
                updated += 1
        # remove deleted files
        fileset = set(files)
        for (p,) in cur.execute("SELECT path FROM files"):
            if p not in fileset:
                cur.execute("DELETE FROM files WHERE path=?", (p,))
                cur.execute("DELETE FROM symbols WHERE file=?", (p,))
        con.commit()
        n_sym = cur.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
        return {"root": str(root_p), "files_seen": len(files), "indexed": indexed,
                "updated": updated, "skipped": skipped, "parse_errors": errors,
                "total_symbols": n_sym}
    finally:
        con.close()


def load_records(root: str | Path) -> tuple[list[FileRecord], list[Symbol]]:
    con = _connect(root)
    try:
        files: list[FileRecord] = []
        for row in con.execute("SELECT path,language,size_bytes,sha256,imports,parse_error,is_test,is_config,is_entrypoint FROM files ORDER BY path"):
            files.append(FileRecord(
                path=row[0], language=row[1], size_bytes=row[2] or 0, sha256=row[3] or "",
                imports=json.loads(row[4] or "[]"), parse_error=row[5],
                is_test=bool(row[6]), is_config=bool(row[7]), is_entrypoint=bool(row[8])))
        syms: list[Symbol] = []
        for row in con.execute("SELECT qualified_name,file,name,kind,lineno,end_lineno,signature,docstring,calls,certainty FROM symbols ORDER BY file,lineno"):
            try:
                calls = json.loads(row[8] or "[]")
            except Exception:
                calls = []
            syms.append(Symbol(qualified_name=row[0], file=row[1], name=row[2], kind=row[3],
                               lineno=row[4], end_lineno=row[5] or row[4],
                               signature=row[6] or "", docstring=row[7] or "",
                               calls=calls, certainty=row[9] or "known"))
        return files, syms
    finally:
        con.close()


def lookup_symbol(root: str | Path, name: str) -> list[Symbol]:
    _, syms = load_records(root)
    out = [s for s in syms if s.name == name or s.qualified_name == name or s.qualified_name.endswith("." + name)]
    return sorted(out, key=lambda s: (s.file, s.lineno))


def read_snippet(root: str | Path, rel: str, lineno: int, end_lineno: int, context: int = 10) -> str:
    p = Path(root) / rel
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return f"<unreadable {rel}: {exc}>"
    lo = max(1, lineno - context)
    hi = min(len(lines), (end_lineno or lineno) + context)
    numbered = [f"{i:4d}  {lines[i-1]}" for i in range(lo, hi + 1)]
    return "\n".join(numbered)
