// What Make says under its box about who makes a picture, while Picture is selected. With no image
// model: a setup strip, or one quiet line where pictures are made without one, by the user's
// ChatGPT plan or drawn by Atlas, which offers OpenRouter beside it. With one: nothing, unless its
// account is out of credit. None while a drawing is asked for, which the line would contradict.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { ImageView } from "../../../contract/generated";
import { answerOf, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { IMAGE_KEY, offeredSignIn } from "../../api/image";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import { connectWords, useConnectOpenRouter } from "../connectors";
import type { Maker } from "./makers";

export function MakeModelStrip({ image, maker = "auto" }: { image: ImageView; maker?: Maker }) {
  // The window outlives the line that opened it: connecting takes the line away.
  const { open, connecting } = useConnectOpenRouter();
  return (
    <>
      <Line image={image} maker={maker} onConnect={open} />
      {connecting}
    </>
  );
}

const LINK = "cursor-pointer underline decoration-ink-4 underline-offset-2 hover:text-ink";

function Line({
  image,
  maker,
  onConnect,
}: {
  image: ImageView;
  maker: Maker;
  onConnect: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const [busy, setBusy] = useState(false);

  const { credit } = image;
  if (maker === "drawing") return null;
  if (image.chosen !== null)
    return credit ? (
      <p data-make-credit="" className="m-0 px-1 text-meta text-ink-3">
        {credit.said}{" "}
        <button
          data-raw="link"
          type="button"
          onClick={() => window.atlas.links.open(credit.at)}
          className={LINK}
        >
          {credit.key}
        </button>
      </p>
    ) : null;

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

  // Someone whose plan makes their pictures isn't asked to pay for them.
  const offered = image.on_plan || reusable ? null : offeredSignIn(image);
  const without = image.on_plan
    ? "Your ChatGPT plan makes the pictures. Or connect"
    : image.draws && !reusable
      ? "Atlas draws pictures itself, in code. For photos and people, connect"
      : null;
  if (without) {
    return (
      <div
        data-make-without-model=""
        className="flex flex-wrap items-center gap-x-3 gap-y-2 px-1 text-meta text-ink-3"
      >
        <p className="m-0">
          {without}{" "}
          <button
            data-raw="link"
            type="button"
            onClick={() => navigator.go("settings", { tab: "image" })}
            className={LINK}
          >
            an image model
          </button>
          .{offered && ` ${offered.provider.name} is ${offered.price}.`}
        </p>
        {offered && (
          <Button size="sm" variant="quiet" onClick={onConnect}>
            {connectWords(offered)}
          </Button>
        )}
      </div>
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
              : offered
                ? `${offered.provider.name} makes them, ${offered.price}, with no key to copy.`
                : "Connect an image provider in Settings › Models › Image."}
          </p>
        </div>
      </div>
      {reusable ? (
        <Button size="sm" variant="primary" disabled={busy} onClick={() => void enableReusable()}>
          Enable {reusable.provider.name}
        </Button>
      ) : (
        <div className="flex flex-none items-center gap-2">
          <Button
            size="sm"
            variant={offered ? "quiet" : "primary"}
            onClick={() => navigator.go("settings", { tab: "image" })}
          >
            {offered ? "Other image models" : "Set up image model"}
          </Button>
          {offered && (
            <Button size="sm" variant="primary" onClick={onConnect}>
              {connectWords(offered)}
            </Button>
          )}
        </div>
      )}
    </section>
  );
}
