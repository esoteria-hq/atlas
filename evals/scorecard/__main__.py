"""Run `PYTHONPATH=. uv run python -m evals.scorecard <build|compare|plan>`."""

from evals.scorecard.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
