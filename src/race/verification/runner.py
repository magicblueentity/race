"""Verification engine: syntax, pytest, ruff, mypy, diff inspection."""
from __future__ import annotations

import py_compile
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from race.config import RaceConfig
from race.models import VerificationResult
from race.workspace.safe import git_status, run_command


def _changed_py_files(root: Path) -> list[str]:
    try:
        out = subprocess.run(["git", "diff", "--name-only"], cwd=str(root),
                             capture_output=True, text=True, timeout=15)
        files = [l.strip() for l in out.stdout.splitlines() if l.strip().endswith(".py")]
        st = git_status(root)
        for line in st.get("files", []):
            parts = line.strip().split(None, 1)
            if len(parts) == 2 and parts[1].endswith(".py") and parts[1] not in files:
                files.append(parts[1])
        return sorted(set(files))
    except Exception:
        return []


def syntax_check(root: str | Path, files: list[str] | None = None) -> dict:
    root_p = Path(root)
    targets = files if files is not None else sorted(str(p) for p in root_p.rglob("*.py") if ".race" not in str(p))[:200]
    errors = []
    checked = 0
    for rel in targets:
        p = root_p / rel if not Path(rel).is_absolute() else Path(rel)
        try:
            with tempfile.NamedTemporaryFile(suffix=".pyc", delete=True):
                pass
            py_compile.compile(str(p), doraise=True)
            checked += 1
        except py_compile.PyCompileError as exc:
            errors.append(str(exc)[:800])
        except OSError as exc:
            errors.append(f"{rel}: {exc}")
    return {"name": "syntax", "ok": not errors, "checked": checked, "errors": errors}


def run_pytest(root: str | Path, cfg: RaceConfig, focused: list[str] | None = None) -> dict:
    if not cfg.verify.allow_pytest or not shutil.which("pytest"):
        return {"name": "pytest", "ok": None, "skipped": True, "reason": "pytest disabled or not installed"}
    args = list(cfg.verify.pytest_args)
    if focused:
        args += focused
    res = run_command(root, "pytest " + " ".join(args), cfg, timeout_s=300, approve=True)
    ok = res["returncode"] == 0
    return {"name": "pytest", "ok": ok, "skipped": False, **res,
            "tail": (res["stdout"] + "\n" + res["stderr"])[-2500:]}


def run_ruff(root: str | Path, cfg: RaceConfig) -> dict:
    if not cfg.verify.allow_ruff or not shutil.which("ruff"):
        return {"name": "ruff", "ok": None, "skipped": True, "reason": "ruff disabled or not installed"}
    res = run_command(root, "ruff check .", cfg, timeout_s=120, approve=True)
    return {"name": "ruff", "ok": res["returncode"] == 0, "skipped": False, **res}


def run_mypy(root: str | Path, cfg: RaceConfig) -> dict:
    if not cfg.verify.allow_mypy or not shutil.which("mypy"):
        return {"name": "mypy", "ok": None, "skipped": True, "reason": "mypy disabled or not installed"}
    res = run_command(root, "mypy .", cfg, timeout_s=300, approve=True)
    return {"name": "mypy", "ok": res["returncode"] == 0, "skipped": False, **res}


def verify(root: str | Path = ".", cfg: RaceConfig | None = None,
           focused: list[str] | None = None, full: bool = False) -> VerificationResult:
    """Run verification suite. Never claims pass without evidence."""
    from race.config import RaceConfig as RC
    from race.repository import discovery as disc
    t0 = time.time()
    root_p = disc.find_repo_root(root)
    cfg = cfg or RC.load(root_p)
    checks: list[dict] = []
    errors: list[str] = []
    changed = _changed_py_files(root_p)
    syn = syntax_check(root_p, changed if changed and not full else None)
    checks.append(syn)
    if not syn["ok"]:
        errors.extend(syn["errors"][:5])
    checks.append(run_ruff(root_p, cfg))
    checks.append(run_pytest(root_p, cfg, focused if not full else None))
    if cfg.verify.allow_mypy:
        checks.append(run_mypy(root_p, cfg))
    # diff inspection: unintended files?
    st = git_status(root_p)
    checks.append({"name": "git-diff", "ok": True, "files": st.get("files", [])})
    for c in checks:
        if c.get("ok") is False:
            tail = c.get("tail") or "\n".join(c.get("errors", []))
            if tail:
                errors.append(f"[{c['name']}] {tail[:1200]}")
    # ok only if every non-skipped check passed
    decisive = [c for c in checks if c.get("ok") is not None]
    ok = bool(decisive) and all(c["ok"] for c in decisive)
    summary = "PASS" if ok else ("FAIL: " + "; ".join(errors[:3])[:500] if errors else "NO EVIDENCE")
    result = VerificationResult(ok=ok, checks=checks, errors=errors[:10],
                                summary=summary, duration_s=round(time.time() - t0, 2))
    try:
        from race.evaluation.metrics import record
        record(root_p, "verify", "", {"ok": ok, "summary": summary[:200]})
    except Exception:
        pass
    return result
