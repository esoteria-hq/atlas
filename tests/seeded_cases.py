"""Hypothesis as a property test here runs it, imported by each such test and by nothing else, so
no other test pays for Hypothesis (its pytest plugin is off, `pyproject.toml`)."""

import os

import hypothesis
from hypothesis.internal.conjecture import providers
from hypothesis.internal.constants_ast import Constants

hypothesis.settings.register_profile(
    "atlas", derandomize=True, database=None, deadline=None, max_examples=50
)
hypothesis.settings.register_profile(
    "explore", derandomize=False, database=None, deadline=None, max_examples=5000
)
hypothesis.settings.load_profile("explore" if os.environ.get("ATLAS_EXPLORE") == "1" else "atlas")

SKIPS_THE_CONSTANT_SCAN = hasattr(providers, "_get_local_constants")
if SKIPS_THE_CONSTANT_SCAN:
    providers._get_local_constants = Constants  # pyright: ignore[reportPrivateUsage] - no setting turns it off
