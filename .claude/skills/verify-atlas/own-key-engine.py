"""Disposable Settings › Model run: Atlas's own model scripted, and the providers a user brings a
key to scripted too (`tests/fakes/fake_model_providers.py`), so saving a key, a refused key and a
chat on the user's key run through the real engine and UI with no real provider."""

import argparse
import sys
from pathlib import Path
from typing import Any

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.harness import own_model
from tests.fakes.fake_model_providers import FakeProviders
from tests.fakes.side_calls import is_auto_review_call, is_coordinator_call, is_side_call

# The one key the scripted providers take, for each of them; any other is refused.
GOOD_KEY = "sk-verify-own-key-that-works"
# What the user's own model answers in a chat, and Atlas's own model, so each says whose it is.
ON_THE_USERS_KEY = "This answer came from your own model key."
ON_ATLASS_KEY = "This answer came from Atlas's own model."


def _a_chats_turn(body: dict[str, Any]) -> bool:
    return bool(body.get("tools")) and not (
        is_side_call(body) or is_auto_review_call(body) or is_coordinator_call(body)
    )


def app_factory():
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != Path(__file__).resolve().parents[3] / ".verify":
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    own_model.use_http(FakeProviders(keys={GOOD_KEY}, fallback=(ON_THE_USERS_KEY,)))
    model = scripted_model()
    model.fallback_reply(ON_ATLASS_KEY, when=_a_chats_turn)
    return create_app(
        openai=model.client(),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
