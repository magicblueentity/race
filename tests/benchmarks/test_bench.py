"""Offline benchmark smoke test."""
from race.evaluation.benchmark import run_benchmark


def test_benchmark_module_imports():
    assert callable(run_benchmark)
