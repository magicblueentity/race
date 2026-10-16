"""Task-specific context compiler with strict token budget.

Pipeline (deterministic):
  parse task -> exact/BM25/graph candidates -> memory instructions ->
  weighted scoring -> dedupe -> budget-knapsack selection -> manifest.
"""
from __future__ import annotations

import hashlib
import subprocess
import time
from pathlib import Path

from race.config import RaceConfig
from race.graph.dependencies import build_edges, callees_of, callers_of
from race.memory.store import MemoryStore
from race.models import ContextManifest, RankedCandidate
from race.repository import discovery as disc
from race.repository.indexer import load_records, read_snippet
from race.retrieval.bm25 import BM25
from race.retrieval.search import build_corpus, extract_terms
from race.tokenizer import TokenCounter


def _git_diff(root: Path, limit_chars: int = 4000) -> str:
    try:
        out = subprocess.run(["git", "diff", "--stat"], cwd=str(root),
                             capture_output=True, text=True, timeout=10)
        stat = out.stdout.strip() if out.returncode == 0 else ""
        out2 = subprocess.run(["git", "diff", "--", "*.py"], cwd=str(root),
                              capture_output=True, text=True, timeout=10)
        diff = out2.stdout.strip() if out2.returncode == 0 else ""
        combined = (stat + "\n" + diff).strip()
        return combined[:limit_chars]
    except Exception:
        return ""


def _git_log(root: Path, n: int = 5) -> str:
    try:
        out = subprocess.run(["git", "log", f"-{n}", "--oneline"], cwd=str(root),
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() if out.returncode == 0 else ""
    except Exception:
        return ""


def compile_context(root: str | Path, task: str, budget_tokens: int | None = None,
                    cfg: RaceConfig | None = None,
                    exclusions: list[str] | None = None,
                    semantic_scores: dict[str, float] | None = None) -> ContextManifest:
    """Compile a budgeted context package. Never exceeds the allocation."""
    from race.config import RaceConfig as RC
    t0 = time.time()
    root_p = disc.find_repo_root(root)
    cfg = cfg or RC.load(root_p)
    total = budget_tokens or cfg.budget.total
    reserved = cfg.budget.reserved_response + cfg.budget.reserved_tools + cfg.budget.reserved_instructions
    for_retrieval = max(0, total - reserved)
    tiny_budget = False
    if for_retrieval <= 0 and total > 0:
        # Tiny budget: scale down reserves proportionally instead of returning
        # an empty package. Total allocation is still never exceeded.
        tiny_budget = True
        reserved = total * 2 // 3
        for_retrieval = total - reserved
    counter = TokenCounter(cfg.provider.model)
    exclusions = exclusions or []
    terms = extract_terms(task)
    files, symbols = load_records(root_p)
    by_qual = {s.qualified_name: s for s in symbols}

    # --- candidate generation ---
    corpus = build_corpus(root_p, files, symbols)
    bm = BM25(corpus)
    lex_query = " ".join(terms["keywords"] + terms["bare"] + terms["symbols"])
    lex = bm.score(lex_query)
    lex_max = max(lex.values()) if lex else 0.0

    file_imports: dict[str, list[str]] = {f.path: list(f.imports) for f in files}
    file_syms: dict[str, list[dict]] = {}
    for s in symbols:
        file_syms.setdefault(s.file, []).append({"name": s.name, "qualified_name": s.qualified_name, "calls": s.calls})
    edges = build_edges(file_syms, file_imports)

    # graph expansion set: exact matches + their callers/callees (1 hop)
    seed_syms: set[str] = set()
    want = set(terms["symbols"]) | set(terms["bare"])
    for s in symbols:
        short = s.qualified_name.split(".")[-1]
        if s.qualified_name in want or s.name in want or short in {w.split(".")[-1] for w in want}:
            # only accept bare-word hits when the word actually equals the symbol short name
            seed_syms.add(s.qualified_name)
    expanded: set[str] = set(seed_syms)
    for q in list(seed_syms):
        expanded.update(callers_of(q, edges)[:5])
        expanded.update(callees_of(q, edges)[:5])

    candidates: list[RankedCandidate] = []
    for key in corpus:
        is_sym = key.startswith("sym:")
        file = key.split("::")[0].split(":", 1)[1]
        sym = key.split("::")[1] if "::" in key else None
        if any(ex in key or ex in file for ex in exclusions):
            continue
        bm_norm = (lex.get(key, 0.0) / lex_max) if lex_max else 0.0
        exact = 1.0 if (sym and sym in seed_syms) or (sym and sym.split(".")[-1] in {w.split(".")[-1] for w in terms["symbols"]}) else 0.0
        graph_rel = 1.0 if sym in expanded else (0.5 if sym and any(sym == e for e in expanded) else 0.0)
        test_rel = 1.0 if ("test" in task.lower() and "test" in file.lower()) else 0.0
        file_hit = 1.0 if any(f in file for f in terms["files"]) else 0.0
        sem = (semantic_scores or {}).get(key, 0.0)
        score = (cfg.retrieval.bm25 * bm_norm + cfg.retrieval.symbol_exact * exact
                 + cfg.retrieval.graph * graph_rel + cfg.retrieval.test * test_rel
                 + 2.0 * file_hit + cfg.retrieval.semantic * sem)
        if is_sym and sym and sym in by_qual:
            s = by_qual[sym]
            text = read_snippet(root_p, s.file, s.lineno, s.end_lineno, context=8)
            certainty = s.certainty
            prov = f"symbol:{s.file}:{s.lineno}"
            reason = "; ".join(filter(None, [
                "exact symbol match" if exact else "",
                "BM25 lexical" if bm_norm > 0.05 else "",
                "call-graph neighbour" if (graph_rel > 0 and not exact) else "",
                "test-relevant" if test_rel else "",
                "mentioned file" if file_hit else "",
                "semantic" if sem > 0 else "",
            ])) or "lexical candidate"
        else:
            # file-level: include header (first 40 lines) rather than whole file
            try:
                lines = (root_p / file).read_text(encoding="utf-8", errors="replace").splitlines()
                text = "\n".join(f"{i+1:4d}  {l}" for i, l in enumerate(lines[:40]))
            except OSError:
                text = ""
            certainty = "known"
            prov = f"file:{file}:1-40"
            reason = "mentioned file" if file_hit else ("BM25 file match" if bm_norm > 0.05 else "file candidate")
        tokens = counter.count(text)
        candidates.append(RankedCandidate(
            key=key, file=file, symbol=sym, kind="symbol" if is_sym else "file-head",
            score=round(score, 4),
            score_parts={"bm25": round(bm_norm, 4), "exact": exact, "graph": graph_rel,
                         "test": test_rel, "file": file_hit, "semantic": round(sem, 4)},
            tokens=tokens, provenance=prov, reason=reason, certainty=certainty, text=text))

    # --- memory instructions (verified first, small, always included if fits) ---
    mem = MemoryStore(root_p)
    mem_items: list[RankedCandidate] = []
    try:
        for e in mem.list():
            if e.status == "stale":
                continue
            txt = f"[{e.category}/{e.status}] {e.title}: {e.body}"
            mem_items.append(RankedCandidate(
                key=f"memory:{e.id}", file=".race/memory.json", symbol=None, kind="memory",
                score=5.0 if e.status == "verified" else 1.0,
                score_parts={"memory": 1.0}, tokens=counter.count(txt),
                provenance=f"memory:{e.id}", reason=f"project {e.category}",
                certainty="known" if e.status == "verified" else "uncertain", text=txt))
    except Exception:
        pass
    mem_items.sort(key=lambda c: -c.score)

    # --- dedupe: drop symbol items whose text is subsumed by an identical key ---
    seen_keys: set[str] = set()
    uniq: list[RankedCandidate] = []
    for c in sorted(candidates, key=lambda c: (-c.score, c.key)):
        if c.key in seen_keys or not c.text.strip():
            continue
        seen_keys.add(c.key)
        uniq.append(c)
    # redundancy penalty: near-duplicate texts (same file+overlap) get down-ranked
    by_file: dict[str, list[RankedCandidate]] = {}
    for c in uniq:
        by_file.setdefault(c.file, []).append(c)

    ordered = sorted(uniq, key=lambda c: (-c.score, c.key))
    # deterministic tie-break already via key sort.

    # --- budget selection (greedy by score density with essential-first) ---
    selected: list[RankedCandidate] = []
    omitted: list[dict] = []
    used = 0
    # memory first (essential, tiny)
    for m in mem_items:
        if used + m.tokens <= for_retrieval:
            selected.append(m)
            used += m.tokens
        else:
            omitted.append({"key": m.key, "score": m.score, "tokens": m.tokens, "why": "budget"})
    for c in ordered:
        if used + c.tokens <= for_retrieval:
            # redundancy penalty: skip 3rd+ item from same file unless high exact score
            same = [s for s in selected if s.file == c.file]
            if len(same) >= 2 and c.score_parts.get("exact", 0) == 0:
                omitted.append({"key": c.key, "score": c.score, "tokens": c.tokens, "why": "redundant"})
                continue
            selected.append(c)
            used += c.tokens
        else:
            omitted.append({"key": c.key, "score": c.score, "tokens": c.tokens, "why": "budget"})
    # git recency note (small, informational)
    warnings: list[str] = []
    if tiny_budget:
        warnings.append(f"budget {total} smaller than configured reserves; reserves scaled to {reserved}")
    diff = _git_diff(root_p)
    _git_log(root_p)  # recency signal folded into diff/stat; kept for provenance
    if diff:
        dt = counter.count(diff)
        if used + dt <= for_retrieval and len(diff) > 0:
            selected.append(RankedCandidate(key="git:diff", file="git:diff", kind="git",
                                            score=0.5, score_parts={"recency": 1.0}, tokens=dt,
                                            provenance="git diff", reason="recent uncommitted changes",
                                            certainty="known", text=diff))
            used += dt
        else:
            warnings.append(f"git diff ({dt} tokens) omitted: budget pressure")
    if not selected:
        warnings.append("context is sparse: no candidates fit the budget; widen budget or narrow exclusions")
    uncertain = sum(1 for c in selected if c.certainty != "known")
    if uncertain:
        warnings.append(f"{uncertain} item(s) are inferred/uncertain (dynamic calls) — verify before use")
    pressure = used / max(1, for_retrieval)
    if pressure > 0.9:
        warnings.append(f"token-budget pressure {pressure:.0%}: {len(omitted)} candidates omitted")

    manifest = ContextManifest(
        task=task, budget_total=total, budget_for_retrieval=for_retrieval,
        tokens_used=used, tokens_reserved=reserved, items=selected, omitted=omitted[:50],
        warnings=warnings,
        config_hash=hashlib.sha256(cfg.model_dump_json().encode()).hexdigest()[:12],
        repo_state=disc.git_head(root_p))
    # record metrics (best effort)
    try:
        from race.evaluation.metrics import record
        record(root_p, "context_compile", task[:120],
               {"tokens_used": used, "budget": for_retrieval, "items": len(selected),
                "omitted": len(omitted), "latency_s": round(time.time() - t0, 3),
                "tokenizer": counter.backend})
    except Exception:
        pass
    return manifest


def render_prompt(manifest: ContextManifest, instructions: str = "") -> str:
    parts = []
    if instructions:
        parts.append(f"# Instructions\n{instructions}")
    parts.append(f"# Task\n{manifest.task}")
    for it in manifest.items:
        parts.append(f"\n## {it.key} ({it.tokens} tokens, score {it.score}; {it.reason}; via {it.provenance})\n{it.text}")
    return "\n".join(parts)
