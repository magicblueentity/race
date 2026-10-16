"""Optional MCP server (stdio JSON-RPC). Not required for CLI use."""
from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS = ["repo.search", "repo.symbol", "context.compile", "task.status", "verify.run"]


def _respond(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def serve(root: str | Path = ".") -> None:
    from race.config import RaceConfig
    from race.context.compiler import compile_context
    from race.repository.indexer import lookup_symbol
    from race.retrieval.search import search as _search
    from race.tasks.engine import load_tasks
    from race.verification.runner import verify as _verify
    root_p = Path(root)
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except Exception:
            continue
        rid, method, params = req.get("id"), req.get("method"), req.get("params", {}) or {}
        try:
            if method == "initialize":
                res = {"protocol": "mcp-stub/0.1", "tools": TOOLS}
            elif method == "tools/list":
                res = {"tools": [{"name": t} for t in TOOLS]}
            elif method in ("tools/call", "call"):
                name = params.get("name", "")
                args = params.get("arguments", {}) or {}
                cfg = RaceConfig.load(root_p)
                if name == "repo.search":
                    res = {"results": _search(root_p, args.get("query", ""), cfg)[:10]}
                elif name == "repo.symbol":
                    res = {"symbols": [s.model_dump() for s in lookup_symbol(root_p, args.get("symbol", ""))]}
                elif name == "context.compile":
                    m = compile_context(root_p, args.get("task", ""), budget_tokens=args.get("budget"), cfg=cfg)
                    res = {"manifest": m.model_dump()}
                elif name == "task.status":
                    res = {"tasks": [t.model_dump() for t in load_tasks(root_p)]}
                elif name == "verify.run":
                    res = {"verification": _verify(root_p, cfg).model_dump()}
                else:
                    raise ValueError(f"unknown tool {name}")
            else:
                raise ValueError(f"unknown method {method}")
            _respond({"id": rid, "result": res})
        except Exception as exc:
            _respond({"id": rid, "error": str(exc)})
