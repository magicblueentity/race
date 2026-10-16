# Benchmark methodology

`race.evaluation.benchmark.run_benchmark(root, tasks, agent_fn, budget, price_per_1k)`:

- Same task list and same token budget for RACE-assisted and naive baseline arms.
- Records per task: context tokens, model calls, model tokens, verify outcome,
  wall time, cost (only when pricing supplied).
- Without a model endpoint (`agent_fn=None`) the harness runs the retrieval side
  and marks model fields unknown — it never invents completions or scores.
- Metrics append to `.race/metrics.jsonl` (secrets scrubbed). Report only numbers
  from actual runs.
