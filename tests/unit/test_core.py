"""Indexing, search, budget, graph tests (offline)."""
import shutil
from pathlib import Path

from race.config import RaceConfig
from race.context.compiler import compile_context
from race.graph.dependencies import build_edges, impact_area
from race.memory.store import MemoryStore
from race.repository.indexer import index_repository, load_records, lookup_symbol
from race.retrieval.bm25 import BM25
from race.retrieval.search import search
from race.tokenizer import TokenCounter

FIX = Path(__file__).parent.parent / "fixtures" / "sample_repo"


def _repo(tmp_path: Path) -> Path:
    dst = tmp_path / "repo"
    shutil.copytree(FIX, dst)
    RaceConfig(project_root=str(dst)).save(dst)
    return dst


def test_index_and_incremental(tmp_path):
    root = _repo(tmp_path)
    s1 = index_repository(root)
    assert s1["total_symbols"] >= 4
    s2 = index_repository(root)
    assert s2["skipped"] >= 1 and s2["updated"] == 0
    (root / "helpers.py").write_text((root / "helpers.py").read_text() + "\n# touch\n")
    s3 = index_repository(root)
    assert s3["updated"] >= 1


def test_handles_syntax_errors(tmp_path):
    root = _repo(tmp_path)
    stats = index_repository(root)
    assert stats["parse_errors"] >= 1  # broken.py
    files, _ = load_records(root)
    broken = next(f for f in files if f.path == "broken.py")
    assert broken.parse_error is not None


def test_lookup_and_search(tmp_path):
    root = _repo(tmp_path)
    index_repository(root)
    assert lookup_symbol(root, "format_name")
    assert not lookup_symbol(root, "no_such_symbol_xyz")
    res = search(root, "format user greeting name")
    assert res and any("format_name" in r["key"] for r in res[:5])


def test_bm25_deterministic():
    docs = {"a": "foo bar foo", "b": "bar baz"}
    assert BM25(docs).score("foo") == BM25(docs).score("foo")
    assert BM25(docs).score("foo")["a"] > BM25(docs).score("foo")["b"]


def test_context_budget_enforced_and_manifest(tmp_path):
    root = _repo(tmp_path)
    index_repository(root)
    cfg = RaceConfig.load(root)
    m = compile_context(root, "fix format_name greeting", budget_tokens=6000, cfg=cfg)
    assert m.tokens_used <= m.budget_for_retrieval, "must never exceed allocation"
    assert m.items and m.config_hash and m.repo_state
    assert all(i.provenance and i.reason for i in m.items)
    # determinism
    m2 = compile_context(root, "fix format_name greeting", budget_tokens=6000, cfg=cfg)
    assert [i.key for i in m.items] == [i.key for i in m2.items]


def test_tokenizer_fallback():
    c = TokenCounter("nonexistent-model-xyz")
    assert c.count("") == 0
    assert c.count("hello world") >= 1


def test_graph_impact():
    edges = build_edges(
        {"a.py": [{"name": "f", "qualified_name": "f", "calls": ["g"]}],
         "b.py": [{"name": "g", "qualified_name": "g", "calls": []}]},
        {"a.py": [], "b.py": []})
    assert "f" in impact_area("g", edges)


def test_memory_roundtrip_no_secrets(tmp_path):
    root = _repo(tmp_path)
    mem = MemoryStore(root)
    e = mem.add("decision", "Use ruff", "We use ruff for lint.")
    assert mem.search("ruff")
    assert e.id in [x.id for x in mem.list()]
    try:
        mem.add("note", "k", "api-key: sk-abcdefghij1234567890")
        raise AssertionError("should have refused secret")
    except ValueError:
        pass
    assert mem.prune()["after"] >= 1
    assert mem.validate() == []


def test_exclusions_and_uncertainty(tmp_path):
    root = _repo(tmp_path)
    index_repository(root)
    m = compile_context(root, "greet", budget_tokens=6000, cfg=RaceConfig.load(root),
                        exclusions=["helpers.py"])
    assert all("helpers.py" not in i.file for i in m.items if i.kind != "memory")
