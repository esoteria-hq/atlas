"""Suite fixtures load lazily: importing the conftest plugins does not eagerly import the engine
or fake providers, while autouse patches still apply if a test imports a target module mid-test."""

import subprocess
import sys

from tests.waits import HANG_GUARD


def test_importing_suite_and_provider_fixtures_stays_lightweight() -> None:
    code = (
        "import sys\n"
        "import tests.suite_fixtures\n"
        "import tests.fakes.provider_fixtures\n"
        "heavy = [\n"
        "    'atlas.api.engine_work',\n"
        "    'atlas.api.github_routines',\n"
        "    'atlas.tools.moving_in',\n"
        "    'tests.fakes.fake_openai',\n"
        "    'tests.fakes.fake_google',\n"
        "]\n"
        "loaded = [m for m in heavy if m in sys.modules]\n"
        "assert not loaded, f'eagerly loaded: {loaded}'\n"
    )
    ran = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
        check=False,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr


def test_autouse_patches_apply_when_target_module_imports_mid_test() -> None:
    from atlas.api import engine_work
    from atlas.store import notifications

    assert engine_work.PASS_EVERY == 0.05
    assert notifications.SETTLE == 0.0
