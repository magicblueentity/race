"""Dependency graph over symbols and files."""
from __future__ import annotations

from race.models import Edge


def build_edges(file_symbols: dict[str, list[dict]], file_imports: dict[str, list[str]]) -> list[Edge]:
    """Build import/call edges. Dynamic calls that cannot be resolved are
    recorded with certainty='uncertain' rather than dropped silently."""
    edges: list[Edge] = []
    # symbol index: short name -> qualified names
    index: dict[str, list[str]] = {}
    for _f, syms in file_symbols.items():
        for s in syms:
            index.setdefault(s["name"], []).append(s["qualified_name"])
    for f, syms in file_symbols.items():
        for s in syms:
            for imp in file_imports.get(f, []):
                edges.append(Edge(src=s["qualified_name"], dst=imp, kind="imports", certainty="known"))
                break  # one file-level import edge per symbol is enough
        for s in syms:
            for call in s.get("calls", [])[:20]:
                short = call.split(".")[-1]
                targets = index.get(short, [])
                if len(targets) == 1:
                    edges.append(Edge(src=s["qualified_name"], dst=targets[0], kind="calls", certainty="known"))
                elif len(targets) > 1:
                    for t in targets[:3]:
                        edges.append(Edge(src=s["qualified_name"], dst=t, kind="calls", certainty="inferred"))
                else:
                    edges.append(Edge(src=s["qualified_name"], dst=call, kind="calls", certainty="uncertain"))
    # file-level import edges
    for f, imps in file_imports.items():
        for imp in imps:
            edges.append(Edge(src=f, dst=imp, kind="imports", certainty="inferred"))
    return edges


def callers_of(symbol: str, edges: list[Edge]) -> list[str]:
    return sorted({e.src for e in edges if e.dst == symbol and e.kind == "calls"})


def callees_of(symbol: str, edges: list[Edge]) -> list[str]:
    return sorted({e.dst for e in edges if e.src == symbol and e.kind == "calls"})


def impact_area(changed: str, edges: list[Edge], depth: int = 2) -> list[str]:
    """Transitive callers up to *depth* — likely impact area of a change."""
    seen = {changed}
    frontier = {changed}
    for _ in range(depth):
        nxt = set()
        for e in edges:
            if e.dst in frontier and e.src not in seen:
                nxt.add(e.src)
        if not nxt:
            break
        seen |= nxt
        frontier = nxt
    seen.discard(changed)
    return sorted(seen)
