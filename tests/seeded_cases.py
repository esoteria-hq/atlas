"""Hypothesis as a property test here runs it, imported by each such test and by nothing else, so
no other test pays for Hypothesis (its pytest plugin is off, `pyproject.toml`). A property test
tries the same 50 cases every run, seeded by the test itself and kept nowhere, so CI never meets a
case the last run didn't; a test that needs more asks for a multiple of the profile's.
`ATLAS_EXPLORE=1` hunts with fresh cases instead, a hundred times as many.

Hypothesis also mixes in literals it parses out of every local module, once per process: seconds
on each worker that runs a property test, and a literal added anywhere in the engine would change
the cases a seeded test tries. Ours draw from their own strategies alone, so it reads none. No
setting turns that off, so its private reader is replaced while it is there, and
`SKIPS_THE_CONSTANT_SCAN` says whether it was (a test of its own fails when it wasn't)."""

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
