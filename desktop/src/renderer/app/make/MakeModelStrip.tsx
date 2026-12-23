// Pre-submit setup strip under MakeBox when Picture is selected without an image model configured;
// one quiet line instead where pictures are made without one, by the user's ChatGPT plan or drawn
// by Atlas; none while a drawing is asked for on a plan, which the line would contradict.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { ImageView } from "../../../contract/generated";
import { answerOf, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { IMAGE_KEY } from "../../api/image";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import type { Maker } from "./makers";

export function MakeModelStrip({
  image,
  kind = "picture",
  maker = "auto",
}: {
  image: ImageView;
  kind?: string;
  maker?: Maker;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const [busy, setBusy] = useState(false);

  if (kind !== "picture" || (image.on_plan && maker === "drawing")) return null;

  const reusable = image.models.find((model) => model.provider.key_from !== null) ?? null;

  const enableReusable = async () => {
    if (!reusable || busy) return;
    setBusy(true);
    const chosen = await attempt(engine.once("image.choose", { model: reusable.id }));
    setBusy(false);
    if (chosen.ok) {
      queries.setQueryData(IMAGE_KEY, answerOf(chosen.value));
      toast(`${reusable.provider.name} image generation enabled.`);
    } else {
      toast(reason(chosen.error));
    }
  };

  const without = image.on_plan
    ? "Your ChatGPT plan makes the pictures. Or connect"
    : image.draws && !reusable
      ? "Atlas draws pictures itself, in code. For a photo's detail and realism, connect"
      : null;
  if (without) {
    return (
      <p data-make-without-model="" className="m-0 px-1 text-meta text-ink-3">
        {without}{" "}
        <button
          data-raw="link"
          type="button"
          onClick={() => navigator.go("settings", { tab: "image" })}
          className="cursor-pointer underline decoration-ink-4 underline-offset-2 hover:text-ink"
        >
          an image model
        </button>
        .
      </p>
    );
  }

  return (
    <section
      aria-label="Image model setup"
      data-make-model-strip=""
      className="flex flex-wrap items-center justify-between gap-3 rounded-sheet bg-paper-2 px-3.5 py-2.5 text-body shadow-(--shadow-edge)"
    >
      <div className="flex min-w-0 items-center gap-2.5">
        <span
          aria-hidden="true"
          className="flex size-7 flex-none items-center justify-center rounded-paper bg-paper text-ink-2 shadow-(--shadow-line)"
        >
          <Icon name="camera" size="s" />
        </span>
        <div className="min-w-0">
          <p className="m-0 text-meta font-medium text-ink">
            {reusable
              ? `Use your ${reusable.provider.name} key for pictures?`
              : "No image model connected"}
          </p>
          <p className="m-0 text-faint text-ink-3">
            {reusable
              ? `Turn on ${reusable.model || reusable.name} in one click.`
              : "Connect an image provider in Settings › Models › Image."}
          </p>
        </div>
      </div>
      {reusable ? (
        <Button size="sm" variant="primary" disabled={busy} onClick={() => void enableReusable()}>
          Enable {reusable.provider.name}
        </Button>
      ) : (
        <Button
          size="sm"
          variant="primary"
          onClick={() => navigator.go("settings", { tab: "image" })}
        >
          Set up image model
        </Button>
      )}
    </section>
  );
}
