"""Tasks, workspace, verification, config edge cases."""
import shutil
from pathlib import Path

from race.config import RaceConfig
from race.evaluation.benchmark import run_benchmark
from race.tasks.engine import decompose, load_tasks, mark, ready_tasks, save_tasks, topo_order
from race.verification.runner import syntax_check
from race.workspace.safe import (
    apply_unified_patch,
    check_command,
    git_status,
    make_patch,
    run_command,
)

FIX = Path(__file__).parent.parent / "fixtures" / "sample_repo"


def _repo(tmp_path: Path) -> Path:
    dst = tmp_path / "repo"
    shutil.copytree(FIX, dst)
    RaceConfig(project_root=str(dst)).save(dst)
    return dst


def test_tasks_persist_and_order(tmp_path):
    root = _repo(tmp_path)
    tasks = decompose(root, "1. fix greeting 2. update docs")
    assert len(tasks) >= 2 and tasks[1].requires == [tasks[0].id]
    save_tasks(root, tasks)
    assert len(load_tasks(root)) == len(tasks)
    assert [t.id for t in topo_order(tasks)][0] == tasks[0].id
    assert ready_tasks(tasks)[0].id == tasks[0].id
    mark(root, tasks[0].id, "done")
    assert ready_tasks(load_tasks(root))[0].id == tasks[1].id


def test_single_atomic_request_is_one_task(tmp_path):
    root = _repo(tmp_path)
    tasks = decompose(root, "fix typo")
    assert len(tasks) == 1 and "assumption" in tasks[0].notes


def test_workspace_policy_and_patch(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    cfg = RaceConfig()
    (root / "a.py").write_text("x = 1\n")
    try:
        check_command("rm -rf /", cfg)
        raise AssertionError("should deny")
    except Exception as exc:
        assert "approval" in str(exc).lower() or "denied" in str(exc).lower()
    patch = make_patch("x = 1\n", "x = 2\n", "a.py")
    # patch binary missing on some machines -> built-in fallback must still work
    res = apply_unified_patch(root, patch, cfg, force=True)
    assert res["ok"] and (root / "a.py").read_text() == "x = 2\n"
    # escape blocked
    bad = make_patch("", "evil", "../evil.py")
    assert apply_unified_patch(root, bad, cfg, force=True)["ok"] is False
    assert git_status(root) is not None


def test_run_command_allows_pytest_prefix(tmp_path):
    cfg = RaceConfig()
    r = run_command(tmp_path, "pytest --collect-only -q", cfg, timeout_s=60)
    assert "cmd" in r  # runs or fails cleanly, never raises for allowed cmds


def test_syntax_check(tmp_path):
    (tmp_path / "ok.py").write_text("x = 1\n")
    (tmp_path / "bad.py").write_text("def f(:\n")
    res = syntax_check(tmp_path, ["ok.py", "bad.py"])
    assert res["ok"] is False and res["checked"] == 1


def test_malformed_config_raises(tmp_path):
    (tmp_path / ".race").mkdir()
    (tmp_path / ".race" / "config.json").write_text("{not json")
    try:
        RaceConfig.load(tmp_path)
        raise AssertionError("should raise")
    except ValueError:
        pass


def test_benchmark_offline_reports_no_model(tmp_path):
    root = _repo(tmp_path)
    out = run_benchmark(root, ["describe helpers"], agent_fn=None, budget=1500)
    assert out["rows"] and out["rows"][0]["status"] == "no-model"
    assert "equal token limits" in out["method"]
