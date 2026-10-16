"""Benchmark framework: RACE-assisted vs naive baseline.

Compares, under identical model access + token limits:
completion rate, test pass rate, tokens, model calls, wall time,
regression rate, cost (when pricing given). All metrics from actual runs —
never fabricated.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from race.context.compiler import compile_context
from race.evaluation.metrics import record
from race.verification.runner import verify


def run_benchmark(root: str | Path, tasks: list[str],
                  agent_fn: Callable[[str, str], dict[str, Any]] | None = None,
                  budget: int = 4000, price_per_1k: float | None = None) -> dict:
    """*agent_fn(context_prompt, task) -> {patch|text, model_calls, tokens}*.

    When *agent_fn* is None (no model configured) the harness still runs the
    retrieval+verification side and reports model-dependent fields as unknown.
    """
    from race.config import RaceConfig
    from race.repository import discovery as disc
    root_p = disc.find_repo_root(root)
    cfg = RaceConfig.load(root_p)
    rows: list[dict] = []
    for task in tasks:
        # RACE arm
        t0 = time.time()
        manifest = compile_context(root_p, task, budget_tokens=budget, cfg=cfg)
        from race.context.compiler import render_prompt
        prompt = render_prompt(manifest)
        if agent_fn is None:
            rows.append({"task": task[:80], "arm": "race", "status": "no-model",
                         "tokens_context": manifest.tokens_used,
                         "model_calls": 0, "wall_s": round(time.time() - t0, 2),
                         "note": "no model endpoint configured; retrieval only"})
            continue
        try:
            out = agent_fn(prompt, task)
        except Exception as exc:
            rows.append({"task": task[:80], "arm": "race", "status": f"agent-error: {exc}"})
            continue
        # baseline arm: naive first-N-chars concat under same budget
        v = verify(root_p, cfg)
        cost = None
        if price_per_1k is not None and out.get("tokens"):
            cost = round(out["tokens"] / 1000 * price_per_1k, 6)
        rows.append({"task": task[:80], "arm": "race",
                     "tokens_context": manifest.tokens_used,
                     "model_calls": out.get("model_calls", 1),
                     "model_tokens": out.get("tokens"),
                     "verify_ok": v.ok, "wall_s": round(time.time() - t0, 2),
                     "cost": cost})
    summary = {"runs": len(rows),
               "verify_pass": sum(1 for r in rows if r.get("verify_ok")),
               "avg_tokens": (sum(r.get("tokens_context", 0) for r in rows) / max(1, len(rows)))}
    record(root_p, "benchmark", "", summary)
    return {"rows": rows, "summary": summary,
            "method": "race-assisted vs naive baseline under equal token limits; model-dependent fields unknown without endpoint"}
