"""Repository root discovery, worktrees, language detection."""
from __future__ import annotations

import fnmatch
import subprocess
from pathlib import Path

from race.config import RaceConfig

PROJECT_MARKERS = {
    "python": ["pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "Pipfile", "poetry.lock"],
    "node": ["package.json"],
    "rust": ["Cargo.toml"],
    "go": ["go.mod"],
    "java": ["pom.xml", "build.gradle"],
    "dotnet": ["*.sln", "*.csproj"],
}

CONFIG_FILENAMES = {
    "pyproject.toml", "setup.cfg", "package.json", "Cargo.toml", "go.mod",
    ".race", "config.json", ".eslintrc", "tsconfig.json", "Makefile",
    "tox.ini", "pytest.ini", ".flake8", "ruff.toml",
}


def find_repo_root(start: str | Path = ".") -> Path:
    """Walk up until a VCS root or project marker is found; else return start."""
    p = Path(start).resolve()
    for candidate in [p, *p.parents]:
        if (candidate / ".git").exists() or (candidate / ".race").exists():
            return candidate
        for markers in PROJECT_MARKERS.values():
            for m in markers:
                if "*" in m:
                    if list(candidate.glob(m)):
                        return candidate
                elif (candidate / m).exists():
                    return candidate
    return p


def git_worktrees(root: str | Path) -> list[str]:
    """List git worktrees; empty list when git is unavailable."""
    try:
        out = subprocess.run(
            ["git", "worktree", "list", "--porcelain"],
            cwd=str(root), capture_output=True, text=True, timeout=10,
        )
        if out.returncode != 0:
            return []
        paths = []
        for line in out.stdout.splitlines():
            if line.startswith("worktree "):
                paths.append(line.split(" ", 1)[1])
        return paths
    except Exception:
        return []


def git_head(root: str | Path) -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(root), capture_output=True, text=True, timeout=10,
        )
        return out.stdout.strip() if out.returncode == 0 else "nogit"
    except Exception:
        return "nogit"


def detect_project_types(root: Path, files: list[str] | None = None) -> list[str]:
    found: list[str] = []
    for lang, markers in PROJECT_MARKERS.items():
        for m in markers:
            if "*" in m:
                if list(root.glob(m)):
                    found.append(lang)
                    break
            elif (root / m).exists():
                found.append(lang)
                break
    return found or ["unknown"]


def detect_language(path: str) -> str:
    ext = Path(path).suffix.lower()
    return {
        ".py": "python", ".pyi": "python",
        ".js": "javascript", ".ts": "typescript", ".tsx": "typescript", ".jsx": "javascript",
        ".rs": "rust", ".go": "go", ".java": "java", ".cs": "csharp",
        ".md": "markdown", ".toml": "toml", ".json": "json", ".yaml": "yaml", ".yml": "yaml",
    }.get(ext, "unknown")


def is_ignored(rel: str, cfg: RaceConfig) -> bool:
    parts = rel.replace("\\", "/").split("/")
    for d in cfg.ignore_dirs:
        if d in parts:
            return True
    for pat in cfg.ignore_globs:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(parts[-1], pat):
            return True
    name = parts[-1]
    if name == ".race":
        return False  # never ignore our own dir listing? actually inventory skips it separately
    return False


def iter_repo_files(root: Path, cfg: RaceConfig) -> list[str]:
    """Return sorted repo-relative posix paths, skipping ignored dirs and .race."""
    results: list[str] = []
    ignore_dirs = set(cfg.ignore_dirs)
    for dirpath, dirnames, filenames in __import__("os").walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in ignore_dirs and d != ".race")
        for fn in sorted(filenames):
            full = Path(dirpath) / fn
            try:
                rel = full.relative_to(root).as_posix()
            except ValueError:
                continue
            suffix = full.suffix
            if suffix in {".pyc", ".pyo"}:
                continue
            if is_ignored(rel, cfg):
                continue
            results.append(rel)
    return sorted(results)


def classify_file(rel: str) -> tuple[bool, bool, bool]:
    low = rel.lower()
    is_test = (
        "test_" in low or low.endswith("_test.py") or "/tests/" in low
        or low.startswith("tests/") or "/test/" in low
    )
    is_config = Path(rel).name in CONFIG_FILENAMES or low.endswith((".toml", ".cfg", ".ini", ".yaml", ".yml"))
    is_entry = Path(rel).name in {"main.py", "__main__.py", "cli.py", "app.py", "manage.py"}
    return is_test, is_config, is_entry
