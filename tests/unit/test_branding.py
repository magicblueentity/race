"""Branding guard: the product is called RACE — no stray old CLI name may remain."""
from pathlib import Path

REPO = Path(__file__).parent.parent.parent
SKIP_DIRS = {".git", ".race", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv", "venv"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def test_no_legacy_product_name():
    needle = "context" + "code"  # assembled so this guard doesn't flag itself
    hits = []
    for p in REPO.rglob("*"):
        if not p.is_file() or p.suffix in SKIP_SUFFIXES:
            continue
        if any(d in p.parts for d in SKIP_DIRS):
            continue
        if p.name.endswith(".egg-info"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if needle in text.lower():
            hits.append(str(p.relative_to(REPO)))
    assert hits == [], f"stale product name found in: {hits}"
