"""CLI integration: offline workflow end to end (no model needed)."""
import shutil
from pathlib import Path

from typer.testing import CliRunner

from race.cli.main import app

runner = CliRunner()
FIX = Path(__file__).parent.parent / "fixtures" / "sample_repo"


def _repo(tmp_path: Path) -> Path:
    dst = tmp_path / "cli"
    shutil.copytree(FIX, dst)
    return dst


def test_cli_workflow(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    monkeypatch.chdir(root)
    assert runner.invoke(app, ["init", "."]).exit_code == 0
    assert runner.invoke(app, ["index", "."]).exit_code == 0
    assert runner.invoke(app, ["map", "."]).exit_code == 0
    assert runner.invoke(app, ["search", "greeting"]).exit_code == 0
    assert runner.invoke(app, ["symbol", "format_name"]).exit_code == 0
    r = runner.invoke(app, ["context", "fix greeting", "--budget", "2000"])
    assert r.exit_code == 0
    assert runner.invoke(app, ["plan", "1. fix greeting 2. verify"]).exit_code == 0
    assert runner.invoke(app, ["task", "--list"]).exit_code == 0
    assert runner.invoke(app, ["memory", "show"]).exit_code == 0
    assert runner.invoke(app, ["status"]).exit_code == 0
    assert runner.invoke(app, ["config", "show"]).exit_code == 0
    assert runner.invoke(app, ["--json", "context", "x", "--budget", "2000"]).exit_code == 0
    # provider + doctor surface (offline: list works, status/ask fail cleanly)
    assert runner.invoke(app, ["providers", "list"]).exit_code == 0
    assert runner.invoke(app, ["providers", "use", "ollama"]).exit_code == 0
    assert runner.invoke(app, ["doctor"]).exit_code in (0, 1)
    r = runner.invoke(app, ["ask", "what does format_name do?"])
    assert r.exit_code in (0, 2)  # 0 with a live server, 2 with setup help offline
    if r.exit_code == 2:
        assert "ollama" in r.output.lower() or "model" in r.output.lower()


class _NoDiffProvider:
    name = "fake:no-diff"
    calls = 0

    def chat(self, messages, **kw):
        from race.providers.openai_compat import ChatResult
        type(self).calls += 1
        return ChatResult(text="I would change things, trust me (no diff attached).", latency_s=0.0)


class _GoodPatchProvider:
    name = "fake:patch"
    calls = 0

    def chat(self, messages, **kw):
        from race.providers.openai_compat import ChatResult
        type(self).calls += 1
        patch = ("--- a/notes_from_race.py\n+++ b/notes_from_race.py\n@@\n"
                 '+"""Added by the RACE agent loop."""\n+X = 1\n')
        return ChatResult(text=f"```diff\n{patch}```\n", latency_s=0.0)


def _repo_without_broken(tmp_path: Path) -> Path:
    dst = tmp_path / "agent"
    shutil.copytree(FIX, dst, ignore=shutil.ignore_patterns("broken.py"))
    return dst


def test_agent_loop_retries_then_fails_without_diff(tmp_path, monkeypatch):
    import race.providers
    root = _repo(tmp_path)
    monkeypatch.chdir(root)
    monkeypatch.setattr(race.providers, "make_provider", lambda cfg: _NoDiffProvider())
    assert runner.invoke(app, ["init", "."]).exit_code == 0
    assert runner.invoke(app, ["index", "."]).exit_code == 0
    assert runner.invoke(app, ["plan", "fix greeting"]).exit_code == 0
    from race.tasks.engine import load_tasks
    tid = load_tasks(root)[0].id
    r = runner.invoke(app, ["task", tid])
    assert r.exit_code == 1  # no diff supplied within retry budget
    assert _NoDiffProvider.calls == 3  # 1 initial + 2 configured repairs
    assert load_tasks(root)[0].status == "failed"


def test_agent_loop_applies_patch_and_verifies(tmp_path, monkeypatch):
    import race.providers
    root = _repo_without_broken(tmp_path)
    monkeypatch.chdir(root)
    monkeypatch.setattr(race.providers, "make_provider", lambda cfg: _GoodPatchProvider())
    assert runner.invoke(app, ["init", "."]).exit_code == 0
    assert runner.invoke(app, ["index", "."]).exit_code == 0
    assert runner.invoke(app, ["plan", "record agent note"]).exit_code == 0
    from race.memory.store import MemoryStore
    from race.tasks.engine import load_tasks
    tid = load_tasks(root)[0].id
    r = runner.invoke(app, ["task", tid, "--budget", "6000"])
    assert r.exit_code == 0
    assert (root / "notes_from_race.py").read_text().strip().endswith("X = 1")
    assert load_tasks(root)[0].status == "done"
    assert MemoryStore(root).search("notes_from_race")  # verified fix recorded
