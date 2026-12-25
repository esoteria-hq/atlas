"""`GenerateImage`: a picture the image model the user picked in Settings › Image
(`image_models`) makes from a description when the user asks for one, published as the task's
file, which the chat shows under the answer, and costed as a model call: held and settled against
the task's spending (`allowances`), and recorded as a traced call of its run (`paid_calls`), which
the run's Trace, `atlas cost` and the spend alarm read
(docs/adr/2026-12-07-the-user-picks-who-makes-atlass-pictures.md). With no image model set up, the
user's ChatGPT plan makes it, at no cost to record, and on any other account the chat's own model
draws it in code (`DrawPicture`), as it does for whoever asks for that
(docs/adr/2026-12-23-an-image-model-makes-the-picture-where-there-is-one.md,
docs/adr/2026-12-22-every-model-draws-pictures-in-code.md), or when the account behind the image
model is out of credit (docs/adr/2026-12-23-openrouter-connects-by-signing-in.md)."""

import asyncio
import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, Field

from atlas import image_models, provider_keys
from atlas.image_models import (
    MOST_REFERENCES,
    PLAN_MODEL,
    PLAN_REFERENCES,
    RATIOS,
    ImageModel,
    PlanHasNoPictures,
    PlanPictureFailed,
    Ratio,
)
from atlas.integrations import image_providers
from atlas.integrations.image_providers import (
    MOST_REFERENCE_BYTES,
    REFERENCE_TYPES,
    NoCredit,
    NotMade,
    Reference,
)
from atlas.store import allowances, model_keys, paid_calls, published_files, tasks
from atlas.store.usage import Usage
from atlas.tools import missing_model
from atlas.tools.arguments import text
from atlas.tools.chat_pictures import reached
from atlas.tools.registry import (
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.services import PlanPictureMaker

NO_ONE_MAKES_PICTURES = (
    "Atlas can't make pictures yet: nobody is set up to make them. "
    "Pick who makes them in Settings › Models › Image."
)
DRAW_IT = (
    "Draw this one yourself, in code: read the drawing-pictures skill, then call DrawPicture. "
    "Don't ask the user to set up an image model."
)


async def image_generate(args: JsonObject, context: ToolContext) -> str:
    description = text(args, "description")
    if not description:
        return tool_error("Describe the picture in description.")
    asked = text(args, "aspect_ratio") or "1:1"
    ratio: Ratio | None = next((each for each in RATIOS if each == asked), None)
    if ratio is None:
        return tool_error(f"aspect_ratio is one of {', '.join(RATIOS)}, not {asked!r}.")
    task = context.run_state.task
    if task is None:
        return tool_error("Make a picture within a task so its file can be kept.")
    model = image_models.in_use()
    key = provider_keys.value(model.key) if model else None
    if _atlas_draws(args, context, picked=model is not None and key is not None):
        return json.dumps({"message": DRAW_IT})
    if model is None or key is None:
        return await _made_with_no_model(description, ratio, args, context)
    references = await _references(
        args.get("reference_images"), model.name, model.references, context
    )
    if isinstance(references, str):
        return tool_error(references)
    held = image_providers.most_cost(model, description, len(references))
    try:
        reservation = allowances.reserve(
            held,
            profile=allowances.of_profile(context.database, context.clock),
            kind=allowances.IMAGE,
        )
    except allowances.AllowanceExceeded as error:
        return tool_error(str(error))
    traced = paid_calls.begin(
        context.database,
        kind="image",
        provider=model.provider.name,
        model=model.model,
        words=description,
        now=context.clock().timestamp(),
    )
    try:
        made = await image_providers.make(model, key, description, ratio, references)
    except NotMade as failed:
        allowances.settle(reservation, failed.cost_usd)
        paid_calls.failed(
            traced,
            status=failed.status,
            message=failed.detail,
            cost_usd=failed.cost_usd or 0.0,
            now=context.clock().timestamp(),
        )
        return _not_made(failed, model, args, context)
    except BaseException:
        # Stopped or broken mid-call: whether the provider charged is unknown, so it stays
        # uncertain.
        allowances.settle(reservation, None)
        paid_calls.cut(traced, now=context.clock().timestamp())
        raise
    allowances.settle(reservation, made.cost_usd)
    paid_calls.answered(
        traced,
        made=f"a {ratio} {made.media_type} picture of {len(made.content):,} bytes",
        usage=Usage(
            input_tokens=made.tokens_in,
            output_tokens=made.tokens_out,
            cost_usd=held if made.cost_usd is None else made.cost_usd,
        ),
        now=context.clock().timestamp(),
    )
    return _published(made.content, made.media_type, args, context)


def _not_made(failed: NotMade, model: ImageModel, args: JsonObject, context: ToolContext) -> str:
    """Why the image model made no picture. Where the user's account can't pay for one, Atlas draws
    it, unless they asked for the image model by name, and says where to put it right."""
    if not isinstance(failed, NoCredit):
        return tool_error(str(failed))
    right = image_providers.put_right(model.provider, failed.short)
    where = f"{right.key} at {right.at}"
    if text(args, "made_by") == "image_model" or not _can_draw(context):
        return tool_error(f"{failed} No picture was made. {where}.")
    short = str(failed).removesuffix(".")
    tell = (
        f"Tell the user in one line, with the link: {short}, so Atlas drew this one itself. "
        f"{where}."
    )
    return json.dumps({"message": f"{DRAW_IT} {tell}"}, ensure_ascii=False)


def _can_draw(context: ToolContext) -> bool:
    return "DrawPicture" in context.catalog.offered and model_keys.can_draw(context.database)


def _atlas_draws(args: JsonObject, context: ToolContext, *, picked: bool) -> bool:
    """Whether the chat's own model draws this picture in code: where the user asks for that, and
    where there is no image model, neither one they `picked` nor their ChatGPT plan's."""
    if not _can_draw(context):
        return False
    asked = text(args, "made_by")
    if asked == "drawing":
        return True
    if picked or asked == "image_model":
        return False
    plan = context.services.plan_pictures
    return plan is None or not plan.available()


async def _made_with_no_model(
    description: str, ratio: Ratio, args: JsonObject, context: ToolContext
) -> str:
    """What stands in for an image model where Atlas doesn't draw: the user's ChatGPT plan where
    their chats run on it, else the setup card."""
    plan = context.services.plan_pictures
    if plan is not None and plan.available():
        return await _made_on_the_plan(plan, description, ratio, args, context)
    return _asked_for_a_model(context)


def _asked_for_a_model(context: ToolContext) -> str:
    """The Model setup card in a chat, or in words where a card can't show."""
    asked = missing_model.model_setup_card_instead(context, "image", "to generate your picture")
    return asked or tool_error(NO_ONE_MAKES_PICTURES)


async def _made_on_the_plan(
    plan: PlanPictureMaker,
    description: str,
    ratio: Ratio,
    args: JsonObject,
    context: ToolContext,
) -> str:
    references = await _references(
        args.get("reference_images"), "Your ChatGPT plan", PLAN_REFERENCES, context
    )
    if isinstance(references, str):
        return tool_error(references)
    traced = paid_calls.begin(
        context.database,
        kind="image",
        provider="ChatGPT plan",
        model=PLAN_MODEL,
        words=description,
        now=context.clock().timestamp(),
    )
    try:
        content = await plan.make(description, ratio, [each.content for each in references])
    except PlanPictureFailed as failed:
        paid_calls.failed(
            traced,
            status=None,
            message=str(failed),
            cost_usd=0.0,
            now=context.clock().timestamp(),
        )
        if isinstance(failed, PlanHasNoPictures):
            if text(args, "made_by") != "image_model" and _can_draw(context):
                return json.dumps({"message": DRAW_IT})
            return _asked_for_a_model(context)
        return tool_error(str(failed))
    except BaseException:
        paid_calls.cut(traced, now=context.clock().timestamp())
        raise
    paid_calls.answered(
        traced,
        made=f"a {ratio} picture of {len(content):,} bytes",
        usage=Usage(),
        now=context.clock().timestamp(),
    )
    return _published(content, "image/png", args, context)


def _published(content: bytes, media_type: str, args: JsonObject, context: ToolContext) -> str:
    """The picture kept as the task's file, which the chat shows, unless the task stopped."""
    task = context.run_state.task
    assert task is not None
    if not tasks.owned(context.database, task, now=context.clock().timestamp()) or (
        context.run_state.stopped and context.run_state.stopped.is_set()
    ):
        return tool_error("The task stopped before the picture could be kept.")
    name = picture_name(text(args, "filename"), media_type, context)
    try:
        file = published_files.publish(
            context.database,
            task_id=task.id,
            session_id=context.session_id,
            name=name,
            content=content,
            digest=hashlib.sha256(content).hexdigest(),
            now=context.clock().timestamp(),
        )
    except (ValueError, OSError) as error:
        return tool_error(f"The picture was made but couldn't be kept: {error}")
    return json.dumps(
        {
            "file": asdict(file),
            "message": f"Made {name}; it shows in the chat.",
            "card": "It shows in the chat by itself; put no MEDIA: line for it.",
        },
        ensure_ascii=False,
    )


async def _references(
    ids: object, maker: str, most: int, context: ToolContext
) -> Sequence[Reference] | str:
    """The pictures `ids` name, each one the user sent in this chat or one Atlas published; else
    why not, naming the first that isn't, or the `most` the `maker` makes a picture from."""
    if ids is None:
        return []
    if not isinstance(ids, list):
        return "reference_images is a list of file ids."
    named = [str(each) for each in cast(list[object], ids)]
    if len(named) > most:
        return f"{maker} makes a picture from at most {most} reference pictures."
    references: list[Reference] = []
    for file_id in named:
        found = await _reference(file_id, context)
        if isinstance(found, str):
            return found
        references.append(found)
    return references


async def _reference(file_id: str, context: ToolContext) -> Reference | str:
    found = reached(file_id, context)
    if found is None:
        return (
            f"No picture {file_id!r} the user sent in this chat or Atlas made: name one by the id "
            "its message or made_files gives."
        )
    if found.media_type not in REFERENCE_TYPES:
        return (
            f"{found.name} isn't a PNG, JPEG or WebP picture, so a picture can't be made from it."
        )
    if found.size > MOST_REFERENCE_BYTES:
        return f"{found.name} is over 50 MB, too big to make a picture from."
    return Reference(found.name, found.media_type, await asyncio.to_thread(found.read))


# The extension a picture's file takes, by what the provider made.
_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}


def picture_name(asked: str | None, media_type: str, context: ToolContext) -> str:
    """The model's name for the file without any folder, with the extension of what was made;
    else the time it was made."""
    stem = Path(Path(asked or "").name).stem.strip(" .")
    if not stem:
        stem = "picture-" + context.clock().astimezone(UTC).strftime("%Y%m%d-%H%M%S")
    return stem + _EXTENSIONS.get(media_type, ".png")


class GenerateImageParams(BaseModel):
    description: str = Field(description="A detailed description of it.")
    aspect_ratio: Literal["1:1", "4:3", "3:4", "16:9", "9:16"] | None = Field(
        default=None,
        description=(
            "The shape the user asked for, else what its use calls for: a story 9:16, a banner, "
            "slide or header 16:9, a poster or cover 3:4. 1:1 otherwise."
        ),
    )
    filename: str | None = Field(
        default=None,
        description=(
            "A name for the file, such as notes-icon.png, without a folder. "
            "Without it, the time it was made names it."
        ),
    )
    reference_images: list[str] | None = Field(
        default=None,
        max_length=MOST_REFERENCES,
        description=(
            "Pictures to make it from, each by its id: a PNG, JPEG or WebP "
            "the user sent in this chat (the file_id its message names) or one Atlas made "
            "(its published_id)."
        ),
    )
    made_by: Literal["drawing", "image_model"] | None = Field(
        default=None,
        description=(
            "Who makes it, only when the user says: drawing when they ask for it drawn in code, "
            "image_model when they ask for an image model. Leave it out otherwise: Atlas picks."
        ),
    )


_SCHEMA: JsonObject = schema_from_model(
    "Make a picture from a text description, as a file the user sees in the chat.\n"
    "Only when the user explicitly asks for a picture (an icon, a mockup, an illustration, a "
    "visual asset); never just to be helpful. Not for data visualizations such as charts, "
    "plots or tables: build those from the data with code or a Canvas.\n"
    "Describe it as an art director briefs a photographer or illustrator, in 80 to 200 words. "
    "First the idea: what makes this picture theirs and not the first one anybody would think of, "
    "still plain at a glance. Then the moment and viewpoint; what it is made as (a photograph with "
    "its lens and light, or a named kind of illustration); the materials, light and colours; what "
    "the user asked for, all of it. Give any words in it exactly, with where they go, and say it "
    "shows no others: an image model fills space with names, prices, slogans and faces of its own. "
    "Set aspect_ratio when the user asks for one. When the user gives pictures to make it from (a "
    "photo they sent, a picture you made), name them in reference_images.\n"
    "Returns the picture file, shown under your answer. Atlas can't "
    "make videos: say so if asked for one.",
    GenerateImageParams,
)

register(
    "GenerateImage",
    _SCHEMA,
    image_generate,
    ends_run=lambda call: call.ok and missing_model.made_a_model_setup_card(call.result),
    makes_file=True,
    namespace="atlas",
    step=("make", "a picture"),
    effects=Effects(acts=True, made_or_sent=True),
)
