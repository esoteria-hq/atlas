# Self-improvement empirical benchmark suite

Measures Atlas's self-improvement loop across six scenarios (deterministic checks + live LLM
evaluation) so architectural versions (`v0` baseline, `v1` bug-fixed, `v2` continual harness,
`v3` closed-loop evaluator) are compared apples-to-apples on the exact same frozen suite.

```sh
PYTHONPATH=. uv run python -m evals.self_improvement.run --label v0-baseline
PYTHONPATH=. uv run python -m evals.self_improvement.run --label v0-live --live --model deepseek-flash --repeat 3
```
