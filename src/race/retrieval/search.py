"""Hybrid search: exact matches + BM25 + symbol/test/graph signals."""
from __future__ import annotations

import re
from pathlib import Path

from race.config import RaceConfig
from race.models import Symbol
from race.repository.indexer import load_records, read_snippet
from race.retrieval.bm25 import BM25

STOP = {"the", "and", "for", "with", "that", "this", "from", "have", "what", "when",
        "where", "which", "into", "fix", "add", "make", "please", "should"}


def extract_terms(task: str) -> dict:
    """Split a task into exact symbols, files, error text and keyword terms."""
    symbols = sorted(set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+", task)))
    files = sorted(set(re.findall(r"[A-Za-z0-9_\-./]+\.(?:py|js|ts|rs|go|java|md|toml|json|yaml)", task)))
    errors = sorted(set(re.findall(r"(?:Error|Exception|Traceback)[^\n]{0,120}", task)))
    words = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", task.lower())
    keywords = sorted({w for w in words if w not in STOP})
    # bare CamelCase / single identifiers that look like symbols
    bare = sorted(set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b", task)))
    return {"symbols": symbols, "files": files, "errors": errors, "keywords": keywords, "bare": bare}


def build_corpus(root, files: list, symbols: list[Symbol]) -> dict[str, str]:
    docs: dict[str, str] = {}
    by_file: dict[str, list[Symbol]] = {}
    for s in symbols:
        by_file.setdefault(s.file, []).append(s)
    for f in files:
        parts = [f.path, f.path.replace("/", " ")]
        for s in by_file.get(f.path, []):
            parts.append(f"{s.qualified_name} {s.signature} {s.docstring}")
        docs[f"file:{f.path}"] = "\n".join(parts)
    for s in symbols:
        docs[f"sym:{s.file}::{s.qualified_name}"] = (
            f"{s.qualified_name} {s.kind} {s.signature}\n{s.docstring}\nfile {s.file}")
    return docs


def search(root: str | Path, query: str, cfg: RaceConfig | None = None,
           limit: int = 20) -> list[dict]:
    """Deterministic hybrid search returning scored dicts with provenance."""
    from race.config import RaceConfig as RC
    root_p = Path(root)
    cfg = cfg or RC.load(root_p)
    files, symbols = load_records(root_p)
    if not files:
        return []
    terms = extract_terms(query)
    corpus = build_corpus(root_p, files, symbols)
    bm = BM25(corpus)
    lex = bm.score(" ".join(terms["keywords"] + terms["bare"]))
    # normalise bm25 to 0..1-ish
    m = max(lex.values()) if lex else 0.0
    results: list[dict] = []
    want_syms = set(terms["symbols"]) | set(terms["bare"])
    for key in corpus:
        parts: dict[str, float] = {}
        parts["bm25"] = (lex.get(key, 0.0) / m) if m else 0.0
        is_sym = key.startswith("sym:")
        file = key.split("::")[0].split(":", 1)[1] if ":" in key else key
        symname = key.split("::")[1] if "::" in key else ""
        # exact symbol match
        exact = 0.0
        for w in want_syms:
            short = w.split(".")[-1]
            if symname == w or symname.endswith("." + w) or symname.split(".")[-1] == short:
                exact = 1.0
                break
        parts["symbol_exact"] = exact
        # test relevance: task mentions test/fix + candidate is test file
        testish = 1.0 if ("test" in query.lower() or "fix" in query.lower()) and "test" in file.lower() else 0.0
        parts["test"] = testish
        # file mention
        parts["file_mention"] = 1.0 if any(f in file for f in terms["files"]) else 0.0
        score = (cfg.retrieval.bm25 * parts["bm25"] + cfg.retrieval.symbol_exact * exact
                 + cfg.retrieval.test * testish + 2.0 * parts["file_mention"])
        # snippet text for symbols
        text = ""
        if is_sym:
            for s in symbols:
                if f"sym:{s.file}::{s.qualified_name}" == key:
                    text = read_snippet(root_p, s.file, s.lineno, s.end_lineno, context=6)
                    break
        results.append({"key": key, "file": file, "symbol": symname or None,
                        "score": round(score, 4), "parts": {k: round(v, 4) for k, v in parts.items()},
                        "text": text})
    results.sort(key=lambda r: (-r["score"], r["key"]))
    return results[:limit]
