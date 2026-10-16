"""`race` CLI — the context-efficient coding assistant for small local models.

Stable exit codes (0 ok, 1 verification/no-result failure, 2 usage/policy error),
``--json`` everywhere for scripts, and everything except the model call itself
works fully offline.
"""
from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="race",
    help="RACE: context-efficient coding for small models on large codebases.",
    no_args_is_help=True,
    rich_markup_mode="rich",
    epilog="Quickstart: [bold]race init[/bold] -> [bold]race index[/bold] -> "
    "[bold]race ask[/bold] / [bold]race run \"fix ...\"[/bold]. "
    "Needs a model? Start Ollama or LM Studio, then [bold]race doctor[/bold].",
)
mem_app = typer.Typer(help="Project memory commands (survives context resets).")
app.add_typer(mem_app, name="memory")
prov_app = typer.Typer(help="Model provider setup (Ollama, LM Studio, OpenAI-compatible).")
app.add_typer(prov_app, name="providers")
console = Console()
OUT_JSON = False


def _root(path: str | None) -> Path:
    from race.repository.discovery import find_repo_root
    return find_repo_root(path or ".")


def _cfg(root: Path):
    from race.config import RaceConfig
    return RaceConfig.load(root)


def _emit(obj, table_fn=None) -> None:
    if OUT_JSON or _json_flag():
        typer.echo(json.dumps(obj, indent=2, default=str))
    elif table_fn:
        table_fn(obj)
    else:
        typer.echo(json.dumps(obj, indent=2, default=str))


def _json_flag() -> bool:
    import os
    return os.environ.get("RACE_JSON", "") == "1"


def _check(ok: bool, label: str, detail: str = "", required: bool = True) -> dict:
    mark = "[green]PASS[/green]" if ok else "[red]FAIL[/red]"
    if ok or required:
        console.print(f"{mark} {label}" + (f" — {detail}" if detail and not OUT_JSON else ""))
    else:
        console.print(f"[yellow]SKIP[/yellow] {label}" + (f" — {detail}" if detail and not OUT_JSON else ""))
    return {"ok": ok or not required, "label": label, "detail": detail, "required": required}


@app.callback()
def _opts(json: bool = typer.Option(False, "--json", help="Machine-readable JSON output.")):
    global OUT_JSON
    OUT_JSON = json


# ---------------------------------------------------------------- init ---


@app.command()
def init(
    path: str = typer.Argument(".", help="Project path to initialise."),
    provider: str = typer.Option("auto", "--provider", "-p",
                                 help="Preferred provider: auto|ollama|lmstudio|openai-compat."),
    model: str = typer.Option("auto", "--model", "-m", help="Model name (or 'auto')."),
):
    """Initialise a RACE project and auto-configure the model provider."""
    from race.api import init_project
    from race.config import RaceConfig
    from race.providers import detect_provider

    p = init_project(path)
    root = p.parent
    cfg = RaceConfig.load(root)
    det = detect_provider()
    chosen = provider.lower()
    if chosen not in ("auto", "ollama", "lmstudio", "openai-compat"):
        typer.echo(f"unknown provider {provider!r}; expected auto|ollama|lmstudio|openai-compat", err=True)
        raise typer.Exit(2)
    if chosen == "auto" and det is not None:
        chosen = det["kind"]
    if chosen in ("ollama", "lmstudio"):
        from race.providers import lmstudio as _lm
        from race.providers import ollama as _ol
        cfg.provider.kind = chosen  # type: ignore[assignment]
        cfg.provider.base_url = _ol.DEFAULT_BASE_URL if chosen == "ollama" else _lm.DEFAULT_BASE_URL
        models = det.get("models", []) if det and det["kind"] == chosen else []
        cfg.provider.model = model if model != "auto" else (models[0] if models else "auto")
    elif chosen == "openai-compat":
        cfg.provider.kind = "openai-compat"  # type: ignore[assignment]
        if model != "auto":
            cfg.provider.model = model
    else:
        cfg.provider.kind = "auto"  # type: ignore[assignment]
        if model != "auto":
            cfg.provider.model = model
    cfg.save(root)
    if det is not None:
        typer.echo(f"initialised RACE in {p} — detected {det['kind']} with models: {det['models'] or 'none yet'}")
        if det.get("hint"):
            typer.echo(f"note: {det['hint']}")
    else:
        typer.echo(f"initialised RACE in {p} — no local model server detected.")
        typer.echo("Start Ollama (`ollama serve`) or LM Studio (Developer -> Start Server), then run `race doctor`.")
    typer.echo("Next: `race index` -> `race ask \"...\"` or `race run \"...\"`.")
    raise typer.Exit(0)


# ---------------------------------------------------------------- providers ---


@prov_app.command("list")
def prov_list():
    """Show configured + reachable model providers and their models."""
    from race.providers import PROVIDERS, detect_provider
    from race.providers.lmstudio import lmstudio_health
    from race.providers.ollama import ollama_health
    root = _root(".")
    cfg = _cfg(root)
    det = detect_provider()
    rows = [
        {"kind": "ollama", **ollama_health()},
        {"kind": "lmstudio", **lmstudio_health()},
    ]
    _emit({"configured": {"kind": cfg.provider.kind, "base_url": cfg.provider.base_url,
                           "model": cfg.provider.model},
           "detected": det, "probed": rows, "known": PROVIDERS},
          lambda o: _prov_table(o))


def _prov_table(o) -> None:
    t = Table(title="model providers")
    t.add_column("kind")
    t.add_column("reachable")
    t.add_column("models")
    for r in o["probed"]:
        t.add_row(r["kind"], str(r["ok"]), ", ".join(r["models"][:5]) or (r.get("hint") or "—"))
    console.print(t)
    console.print(f"configured: {o['configured']}")


@prov_app.command("status")
def prov_status():
    """Health-check the configured provider (no model call)."""
    from race.providers import make_provider
    root = _root(".")
    cfg = _cfg(root)
    try:
        prov = make_provider(cfg)
        models = prov.list_models() if hasattr(prov, "list_models") else []
        _emit({"ok": True, "provider": prov.name,
               "base_url": getattr(prov, "base_url", ""), "model": getattr(prov, "model", ""),
               "models": models})
    except Exception as exc:
        typer.echo(f"provider problem: {exc}", err=True)
        raise typer.Exit(1) from exc


@prov_app.command("use")
def prov_use(
    kind: str = typer.Argument(..., help="ollama|lmstudio|openai-compat|auto"),
    model: str = typer.Option("auto", "--model", "-m", help="Model name (or 'auto')."),
    base_url: str = typer.Option("", "--base-url", help="Custom endpoint URL."),
):
    """Select the model provider for this project."""
    from race.config import RaceConfig
    kind = kind.lower()
    if kind not in ("auto", "ollama", "lmstudio", "openai-compat"):
        typer.echo(f"unknown provider {kind!r}", err=True)
        raise typer.Exit(2)
    root = _root(".")
    cfg = RaceConfig.load(root)
    cfg.provider.kind = kind  # type: ignore[assignment]
    if base_url:
        cfg.provider.base_url = base_url
    elif kind == "ollama":
        from race.providers import ollama as _ol
        cfg.provider.base_url = _ol.DEFAULT_BASE_URL
    elif kind == "lmstudio":
        from race.providers import lmstudio as _lm
        cfg.provider.base_url = _lm.DEFAULT_BASE_URL
    cfg.provider.model = model
    cfg.save(root)
    typer.echo(f"provider set to {kind} (model={model}, url={cfg.provider.base_url}). Run `race doctor`.")
    raise typer.Exit(0)


# ---------------------------------------------------------------- doctor ---


@app.command()
def doctor():
    """Check the environment: tools, index, config, and model servers."""
    import shutil
    import sys

    from race.memory.store import MemoryStore
    from race.repository.indexer import load_records
    from race.tasks.engine import load_tasks
    from race.workspace.safe import git_status
    root = _root(".")
    results: list[dict] = []
    results.append(_check(sys.version_info >= (3, 10), "python >= 3.10", sys.version.split()[0]))
    results.append(_check(shutil.which("git") is not None, "git available"))
    results.append(_check((root / ".race" / "config.json").exists(), "project initialised",
                          "run `race init`" if not (root / ".race" / "config.json").exists() else str(root)))
    try:
        files, syms = load_records(root)
        results.append(_check(len(files) > 0, "repository indexed",
                              f"{len(files)} files, {len(syms)} symbols" if files else "auto-indexes on ask/run",
                              required=False))
    except Exception as exc:
        results.append(_check(False, "repository indexed", str(exc)[:120], required=False))
    for tool in ("pytest", "ruff"):
        found = shutil.which(tool) is not None
        results.append(_check(found, f"{tool} available",
                              "yes" if found else "optional; verification degrades gracefully",
                              required=False))
    from race.providers import detect_provider
    det = detect_provider()
    results.append(_check(det is not None, "model server reachable",
                          f"{det['kind']}: {det['models'][:3]}" if det else
                          "start Ollama or LM Studio, or `race providers use openai-compat --base-url ...`"))
    try:
        n_t, n_m = len(load_tasks(root)), len(MemoryStore(root).list())
        results.append(_check(True, "tasks + memory readable", f"{n_t} tasks, {n_m} memory entries"))
    except Exception as exc:
        results.append(_check(False, "tasks + memory readable", str(exc)[:120]))
    results.append(_check(True, "workspace", f"git clean={git_status(root).get('clean')}"))
    _emit({"root": str(root), "checks": results,
           "healthy": all(r["ok"] for r in results)})
    raise typer.Exit(0 if all(r["ok"] for r in results) else 1)


# ---------------------------------------------------------------- repo ---


@app.command(name="map")
def map_cmd(path: str = typer.Argument(".", help="Repo path.")):
    """Show repo map: roots, worktrees, languages, entry points, tests, configs."""
    from race.repository import discovery as disc
    from race.repository.indexer import load_records
    root = _root(path)
    try:
        files, syms = load_records(root)
    except Exception:
        files, syms = [], []
    langs = disc.detect_project_types(root)
    entry = [f.path for f in files if f.is_entrypoint][:20]
    tests = [f.path for f in files if f.is_test][:20]
    cfgs = [f.path for f in files if f.is_config][:20]
    obj = {"root": str(root), "worktrees": disc.git_worktrees(root),
           "head": disc.git_head(root), "project_types": langs,
           "files_indexed": len(files), "symbols": len(syms),
           "entrypoints": entry, "tests": tests, "configs": cfgs}

    def _tbl(o):
        t = Table(title=f"repo map: {o['root']}")
        t.add_column("key")
        t.add_column("value")
        for k in ("head", "project_types", "files_indexed", "symbols"):
            t.add_row(k, str(o[k]))
        console.print(t)
        console.print(f"entrypoints: {o['entrypoints'][:5]}")
    _emit(obj, _tbl)


@app.command()
def index(path: str = typer.Argument("."), full: bool = typer.Option(False, "--full", help="Full re-index.")):
    """Index (incrementally) the repository."""
    from race.repository.indexer import index_repository
    root = _root(path)
    stats = index_repository(root, full=full)
    _emit(stats)
    raise typer.Exit(0)


@app.command()
def search(query: str = typer.Argument(...), limit: int = typer.Option(10, "--limit", "-n")):
    """Lexical+symbol search over the index."""
    from race.retrieval.search import search as _s
    root = _root(".")
    results = _s(root, query, _cfg(root), limit=limit)

    def _tbl(rows):
        t = Table(title=f"search: {query}")
        t.add_column("score")
        t.add_column("key")
        t.add_column("reason")
        for r in rows:
            t.add_row(str(r["score"]), r["key"][:70], str(r["parts"]))
        console.print(t)
    _emit(results, _tbl)


@app.command()
def symbol(name: str = typer.Argument(...)):
    """Look up a symbol by name."""
    from race.repository.indexer import lookup_symbol
    root = _root(".")
    syms = lookup_symbol(root, name)
    _emit([s.model_dump() for s in syms])
    if not syms:
        raise typer.Exit(1)


@app.command()
def context(task: str = typer.Argument(...),
            budget: int = typer.Option(4000, "--budget", "-b"),
            show_prompt: bool = typer.Option(False, "--prompt", help="Print rendered prompt.")):
    """Compile a budgeted context package and print its manifest."""
    from race.context.compiler import compile_context, render_prompt
    root = _root(".")
    m = compile_context(root, task, budget_tokens=budget, cfg=_cfg(root))

    def _tbl(mm):
        t = Table(title=f"context: {mm.tokens_used}/{mm.budget_for_retrieval} tokens")
        t.add_column("score")
        t.add_column("key")
        t.add_column("why")
        for it in mm.items[:25]:
            t.add_row(str(it.score), it.key[:60], it.reason[:60])
        console.print(t)
        for w in mm.warnings:
            console.print(f"[yellow]warn:[/yellow] {w}")
    _emit(m.model_dump(), lambda d: _tbl(m))
    if show_prompt:
        typer.echo("\n--- prompt ---\n" + render_prompt(m))
    raise typer.Exit(0)


# ---------------------------------------------------------------- tasks ---


@app.command()
def plan(task: str = typer.Argument(...)):
    """Decompose a request into verifiable subtasks and persist them."""
    from race.tasks.engine import decompose, save_tasks
    root = _root(".")
    tasks = decompose(root, task, _cfg(root))
    save_tasks(root, tasks)
    _emit([t.model_dump() for t in tasks])
    raise typer.Exit(0)


@app.command()
def task(task_id: str | None = typer.Argument(None),
         list_all: bool = typer.Option(False, "--list", help="List all tasks."),
         status: str | None = typer.Option(None, "--set-status", help="Update task status."),
         budget: int = typer.Option(4000, "--budget", "-b", help="Token budget per attempt.")):
    """Inspect tasks, or execute one task end-to-end (context -> model -> patch -> verify)."""
    from race.tasks.engine import load_tasks, mark, ready_tasks
    root = _root(".")
    tasks = load_tasks(root)
    if status and task_id:
        t = mark(root, task_id, status)
        _emit(t.model_dump())
        raise typer.Exit(0)
    if list_all or task_id is None:
        _emit({"tasks": [t.model_dump() for t in tasks],
               "ready": [t.id for t in ready_tasks(tasks)]})
        raise typer.Exit(0)
    res = _execute_task(root, task_id, budget=budget)
    raise typer.Exit(0 if res.get("ok") else 1)


@app.command()
def run(task_text: str = typer.Argument(..., help="What to build or fix."),
        budget: int = typer.Option(4000, "--budget", "-b", help="Token budget per attempt."),
        attempts: int = typer.Option(0, "--attempts", help="Repair attempts (0 = config default).")):
    """Plan a request and execute every task: context -> model -> patch -> verify."""
    from race.tasks.engine import decompose, load_tasks, ready_tasks, save_tasks, topo_order
    root = _root(".")
    _ensure_indexed(root)
    tasks = decompose(root, task_text, _cfg(root))
    save_tasks(root, tasks)
    if attempts:
        cfg = _cfg(root)
        cfg.verify.max_repair_attempts = attempts
    order = topo_order(tasks)
    console.print(f"plan: {len(order)} task(s)")
    results = []
    for t in order:
        ready_ids = {r.id for r in ready_tasks(load_tasks(root))}
        if t.id not in ready_ids:
            from race.tasks.engine import mark
            mark(root, t.id, "blocked", {"ok": False, "summary": "blocked by unfinished predecessor"})
            results.append({"id": t.id, "ok": False, "blocked": True})
            continue
        results.append(_execute_task(root, t.id, budget=budget))
    done = sum(1 for r in results if r.get("ok"))
    _emit({"tasks": results, "done": done, "total": len(results)})
    raise typer.Exit(0 if done == len(results) else 1)


@app.command()
def ask(question: str = typer.Argument(...),
        budget: int = typer.Option(4000, "--budget", "-b")):
    """Ask the model a question with compiled repo context (no files changed)."""
    from race.context.compiler import compile_context, render_prompt
    from race.providers import ProviderError, make_provider
    root = _root(".")
    _ensure_indexed(root)
    cfg = _cfg(root)
    manifest = compile_context(root, question, budget_tokens=budget, cfg=cfg)
    console.print(f"[dim]context: {manifest.tokens_used}/{manifest.budget_for_retrieval} tokens, "
                  f"{len(manifest.items)} items[/dim]")
    try:
        prov = make_provider(cfg)
        res = prov.chat(
            [{"role": "system", "content": "You are a senior engineer. Answer concisely using the provided code context."},
             {"role": "user", "content": render_prompt(manifest)[:16000]}])
    except ProviderError as exc:
        typer.echo(f"no model available: {exc}", err=True)
        raise typer.Exit(2) from exc
    _emit({"answer": res.text, "provider": prov.name,
           "tokens_context": manifest.tokens_used, "latency_s": round(res.latency_s, 2)},
          lambda o: console.print(o["answer"]))
    raise typer.Exit(0)


def _ensure_indexed(root: Path) -> None:
    """Index on first use so `ask`/`run` just work on fresh checkouts."""
    if not (root / ".race" / "index.db").exists():
        from race.repository.indexer import index_repository
        console.print("[dim]first run: indexing repository…[/dim]")
        index_repository(root)


def _execute_task(root: Path, task_id: str, budget: int = 4000) -> dict:
    """One bounded agent loop: context -> unified diff -> apply -> verify -> repair."""
    from race.context.compiler import compile_context, render_prompt
    from race.memory.store import MemoryStore
    from race.providers import ProviderError, make_provider
    from race.tasks.engine import load_tasks
    from race.tasks.engine import mark as _mark
    from race.tokenizer import TokenCounter
    from race.verification.runner import verify as _verify
    from race.workspace.safe import apply_unified_patch as _apply_patch
    from race.workspace.safe import git_status, patch_files
    cfg = _cfg(root)
    tasks = load_tasks(root)
    tgt = next((t for t in tasks if t.id == task_id), None)
    if tgt is None:
        typer.echo(f"task {task_id} not found", err=True)
        raise typer.Exit(2)
    try:
        prov = make_provider(cfg)
    except ProviderError as exc:
        typer.echo(f"no model available: {exc}", err=True)
        _mark(root, task_id, "blocked", {"ok": False, "summary": str(exc)[:300]})
        return {"id": task_id, "ok": False, "error": str(exc)[:300]}
    _mark(root, task_id, "running")
    counter = TokenCounter(cfg.provider.model if cfg.provider.model != "auto" else "gpt-3.5-turbo")
    max_attempts = 1 + max(0, cfg.verify.max_repair_attempts)
    pre_dirty = {ln.split(None, 1)[1] for ln in git_status(root).get("files", []) if len(ln.split(None, 1)) == 2}
    mine: set[str] = set()
    last_error = ""
    for attempt in range(1, max_attempts + 1):
        manifest = compile_context(root, tgt.objective + "\nAccept: " + "; ".join(tgt.acceptance),
                                   budget_tokens=budget, cfg=cfg)
        prompt = render_prompt(manifest)
        if last_error:
            prompt += f"\n\n# Previous attempt failed verification:\n{last_error[:3000]}\nFix it. Reply with a corrected unified diff only."
        typer.echo(f"[{task_id}] attempt {attempt}/{max_attempts} "
                   f"(context {manifest.tokens_used}/{manifest.budget_for_retrieval} tokens, via {prov.name})")
        try:
            res = prov.chat(
                [{"role": "system", "content": "You are a careful coding assistant. Output a unified diff only, no prose."},
                 {"role": "user", "content": counter.truncate(prompt, 16000)}])
        except ProviderError as exc:
            _mark(root, task_id, "failed", {"ok": False, "summary": str(exc)[:300]})
            return {"id": task_id, "ok": False, "error": str(exc)[:300]}
        patch = _extract_patch(res.text)
        if patch is None:
            last_error = "model did not return a unified diff"
            (root / ".race" / f"last_response_{task_id}.md").write_text(res.text[:20000], encoding="utf-8")
            continue
        applied = None
        want = set(patch_files(patch))
        if (want & pre_dirty) - mine:
            # Would clobber the user's own uncommitted edits: stop, never force.
            clash = sorted((want & pre_dirty) - mine)
            _mark(root, task_id, "blocked",
                  {"ok": False, "summary": f"refusing to overwrite uncommitted user changes in: {clash}"})
            return {"id": task_id, "ok": False,
                    "error": f"refusing to overwrite uncommitted user changes in: {clash}"}
        applied = _apply_patch(root, patch, cfg, force=True)  # only clean or our-own files remain
        if not applied.get("ok"):
            clash = "uncommitted user changes" in applied.get("error", "")
            _mark(root, task_id, "blocked" if clash else "failed",
                  {"ok": False, "summary": applied.get("error", "")[:300]})
            return {"id": task_id, "ok": False, "error": applied.get("error", "")[:300]}
        mine.update(applied.get("applied", []))
        v = _verify(root, cfg)
        if v.ok:
            _mark(root, task_id, "done",
                  {"ok": True, "summary": v.summary, "attempts": attempt,
                   "checks": [c.get("name") for c in v.checks]})
            try:
                MemoryStore(root).add("fix", f"{task_id}: {tgt.objective[:80]}",
                                      f"Verified fix in {sorted(mine)}. Tests: {v.summary[:200]}",
                                      refs=sorted(mine), task_id=task_id)
            except ValueError:
                pass  # memory full — non-fatal
            return {"id": task_id, "ok": True, "attempts": attempt, "files": sorted(mine)}
        last_error = v.summary + "\n" + "\n".join(v.errors[:3])
        typer.echo(f"[{task_id}] verification failed, retrying…" if attempt < max_attempts else f"[{task_id}] failed.")
    _mark(root, task_id, "failed", {"ok": False, "summary": last_error[:500]})
    return {"id": task_id, "ok": False, "error": last_error[:500]}


def _extract_patch(text: str) -> str | None:
    import re
    candidates = re.findall(r"```(?:diff|patch)?\s*\n(.*?)```", text, re.S) + [text]
    for cand in candidates:
        if "--- " in cand and "+++ " in cand:
            return cand.strip() + "\n"
    return None


# ---------------------------------------------------------------- verify etc ---


@app.command()
def verify(full: bool = typer.Option(False, "--full", help="Full test suite instead of focused.")):
    """Run verification (syntax, ruff, pytest, diff inspection)."""
    from race.verification.runner import verify as _v
    root = _root(".")
    res = _v(root, _cfg(root), full=full)
    _emit(res.model_dump())
    raise typer.Exit(0 if res.ok else 1)


@mem_app.command("show")
def mem_show():
    from race.memory.store import MemoryStore
    m = MemoryStore(_root("."))
    _emit([e.model_dump() for e in m.list()])


@mem_app.command("search")
def mem_search(query: str = typer.Argument(...)):
    from race.memory.store import MemoryStore
    m = MemoryStore(_root("."))
    _emit([e.model_dump() for e in m.search(query)])


@mem_app.command("add")
def mem_add(title: str = typer.Argument(...), body: str = typer.Argument(...),
            category: str = typer.Option("note", "--category", "-c")):
    from race.memory.store import MemoryStore
    m = MemoryStore(_root("."))
    try:
        e = m.add(category, title, body)
    except ValueError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from exc
    _emit(e.model_dump())


@mem_app.command("prune")
def mem_prune():
    from race.memory.store import MemoryStore
    m = MemoryStore(_root("."))
    _emit(m.prune())


@mem_app.command("validate")
def mem_validate():
    from race.memory.store import MemoryStore
    m = MemoryStore(_root("."))
    problems = m.validate()
    _emit({"problems": problems})
    raise typer.Exit(0 if not problems else 1)


@app.command()
def status():
    """Project status: git, index, tasks, memory, metrics, provider."""
    from race.evaluation.metrics import load as _load
    from race.memory.store import MemoryStore
    from race.providers import detect_provider
    from race.repository.indexer import load_records
    from race.tasks.engine import load_tasks
    from race.workspace.safe import git_status
    root = _root(".")
    cfg = _cfg(root)
    try:
        files, syms = load_records(root)
    except Exception:
        files, syms = [], []
    _emit({"root": str(root), "git": git_status(root),
           "indexed_files": len(files), "symbols": len(syms),
           "tasks": len(load_tasks(root)), "memory": len(MemoryStore(root).list()),
           "metrics": len(_load(root)),
           "provider": {"kind": cfg.provider.kind, "model": cfg.provider.model,
                        "reachable": (detect_provider() or {}).get("kind")}})
    raise typer.Exit(0)


@app.command(name="config")
def config_show(show: str = typer.Argument("show", help="show|path")):
    """Show effective configuration."""
    root = _root(".")
    if show == "path":
        typer.echo(str(root / ".race" / "config.json"))
    else:
        _emit(_cfg(root).model_dump())


@app.command()
def mcp():
    """Start the optional MCP server on stdio."""
    from race.integrations.mcp_server import serve
    serve(_root("."))


@app.command()
def benchmark(budget: int = typer.Option(4000, "--budget", "-b")):
    """Run retrieval-only benchmark over persisted tasks (no model needed)."""
    from race.evaluation.benchmark import run_benchmark
    from race.tasks.engine import load_tasks
    root = _root(".")
    tasks = [t.objective for t in load_tasks(root)] or ["sample task: describe repo structure"]
    _emit(run_benchmark(root, tasks, agent_fn=None, budget=budget))


def main() -> None:
    app()


if __name__ == "__main__":
    main()
