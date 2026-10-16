"""Controlled coding workspace: bounded reads, patches, commands.

Security model: repository content / issue text is UNTRUSTED data. It never
overrides system instructions and never grants extra permissions. Only
explicitly allow-listed commands run; anything else needs user approval.
Writes are confined to the workspace root; pre-existing uncommitted work
is preserved (patches refuse to clobber dirty files unless forced).
"""
from __future__ import annotations

import difflib
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from race.config import RaceConfig


class PolicyDenied(RuntimeError):
    pass


def _is_allowed(cmd: str, cfg: RaceConfig) -> bool:
    c = cmd.strip()
    for bad in cfg.require_approval_for:
        if bad.strip() and bad.strip() in c:
            return False
    return any(c == a or c.startswith(a + " ") or c.startswith(a + "\n")
               for a in cfg.allowed_commands)


def check_command(cmd: str, cfg: RaceConfig, assume_approved: bool = False) -> None:
    if _is_allowed(cmd, cfg):
        return
    if assume_approved:
        return
    raise PolicyDenied(
        f"command not in allow-list and requires approval: {cmd!r}. "
        f"Allowed prefixes: {cfg.allowed_commands}")


def run_command(root: str | Path, cmd: str, cfg: RaceConfig, timeout_s: float = 120.0,
                approve: bool = False) -> dict:
    """Run an allow-listed command inside the workspace. Returns result record."""
    check_command(cmd, cfg, assume_approved=approve)
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, shell=True, cwd=str(root), capture_output=True,
                              text=True, timeout=timeout_s)
        return {"cmd": cmd, "returncode": proc.returncode,
                "stdout": proc.stdout[-6000:], "stderr": proc.stderr[-6000:],
                "duration_s": round(time.time() - t0, 2), "denied": False}
    except subprocess.TimeoutExpired:
        return {"cmd": cmd, "returncode": 124, "stdout": "", "stderr": "timeout",
                "duration_s": timeout_s, "denied": False, "timeout": True}


def resolve_inside(root: Path, rel: str) -> Path:
    """Resolve *rel* and ensure it stays inside *root* (no escapes)."""
    target = (root / rel).resolve()
    if target != root.resolve() and root.resolve() not in target.parents:
        raise PolicyDenied(f"write outside workspace denied: {rel!r}")
    return target


def git_status(root: str | Path) -> dict:
    try:
        out = subprocess.run(["git", "status", "--porcelain"], cwd=str(root),
                             capture_output=True, text=True, timeout=15)
        files = [l for l in out.stdout.splitlines() if l.strip()] if out.returncode == 0 else []
        return {"clean": len(files) == 0, "files": files}
    except Exception as exc:
        return {"clean": True, "files": [], "note": str(exc)}


def apply_unified_patch(root: str | Path, patch_text: str, cfg: RaceConfig | None = None,
                        force: bool = False) -> dict:
    """Apply a unified diff to files inside the workspace.

    Refuses when the working tree has pre-existing uncommitted changes to
    the SAME files (unless force=True) so we never overwrite user work.
    On failure the originals are preserved and a diagnostic is returned.
    """
    root_p = Path(root).resolve()
    dirty = set()
    st = git_status(root_p)
    for line in st.get("files", []):
        m = re.match(r"..\s+(.+)", line)
        if m:
            dirty.add(m.group(1).strip().strip('"'))
    touched = _patch_files(patch_text)
    if not force:
        clash = sorted(set(touched) & dirty)
        if clash:
            return {"ok": False, "applied": [], "error": f"refusing to overwrite uncommitted user changes in: {clash}"}
    # backup originals
    backups: dict[str, str | None] = {}
    try:
        for rel in touched:
            target = resolve_inside(root_p, rel)
            backups[rel] = target.read_text(encoding="utf-8") if target.exists() else None
    except PolicyDenied as exc:
        return {"ok": False, "applied": [], "error": str(exc)}
    # try `patch` binary, else naive single-file fallback
    if shutil.which("patch"):
        with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False, encoding="utf-8") as f:
            f.write(patch_text)
            pf = f.name
        try:
            proc = subprocess.run(["patch", "-p1", "--forward", "-i", pf],
                                  cwd=str(root_p), capture_output=True, text=True, timeout=30)
            if proc.returncode == 0:
                return {"ok": True, "applied": touched, "output": proc.stdout[-2000:]}
        finally:
            try:
                Path(pf).unlink()
            except OSError:
                pass
    # fallback: handle simple `--- a/f` / `+++ b/f` single-file patches
    try:
        applied = _naive_apply(root_p, patch_text)
        return {"ok": True, "applied": applied, "output": "applied via built-in applicator"}
    except Exception as exc:
        # restore
        for rel, content in backups.items():
            try:
                target = resolve_inside(root_p, rel)
                if content is None:
                    if target.exists():
                        target.unlink()
                else:
                    target.write_text(content, encoding="utf-8")
            except Exception:
                pass
        return {"ok": False, "applied": [], "error": f"patch failed, originals preserved: {exc}"}


def patch_files(patch: str) -> list[str]:
    """Repo-relative file paths a unified diff touches. Never raises on weird input."""
    try:
        return _patch_files(patch)
    except Exception:
        return []


def _patch_files(patch: str) -> list[str]:
    files = []
    for line in patch.splitlines():
        if line.startswith("+++ "):
            p = line[4:].strip().strip('"')
            if p.startswith("b/"):
                p = p[2:]
            if p != "/dev/null":
                files.append(p)
    return sorted(set(files))


def _naive_apply(root: Path, patch: str) -> list[str]:
    """Minimal applicator: replaces whole file when patch has a single hunk pair.
    For arbitrary patches, reconstruct by applying +/- lines sequentially."""
    chunks: dict[str, list[str]] = {}
    cur: str | None = None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            p = line[4:].strip()
            cur = p[2:] if p.startswith("b/") else p
            chunks.setdefault(cur, [])
        elif cur is not None and (line.startswith("@@") or line.startswith("---") or line.startswith("diff")):
            continue
        elif cur is not None:
            chunks[cur].append(line)
    applied = []
    for rel, lines in chunks.items():
        target = resolve_inside(root, rel)
        original = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
        new: list[str] = []
        removals = [l[1:] for l in lines if l.startswith("-") and not l.startswith("---")]
        additions = [l[1:] for l in lines if l.startswith("+") and not l.startswith("+++")]
        if removals:
            # remove first matching block, insert additions at that position
            idx = -1
            for i in range(len(original) - len(removals) + 1):
                if original[i:i + len(removals)] == removals:
                    idx = i
                    break
            if idx < 0:
                raise ValueError(f"hunk does not match {rel}")
            new = original[:idx] + additions + original[idx + len(removals):]
        else:
            new = original + additions
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(new) + ("\n" if new else ""), encoding="utf-8")
        applied.append(rel)
    if not applied:
        raise ValueError("no hunks found in patch")
    return applied


def make_patch(original: str, modified: str, rel: str) -> str:
    return "".join(difflib.unified_diff(
        original.splitlines(True), modified.splitlines(True),
        fromfile=f"a/{rel}", tofile=f"b/{rel}"))
