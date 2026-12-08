// Settings › Image: who makes the pictures Atlas makes when the user asks for one. Each provider
// is a card with its model, set up by pasting the user's own key, which the engine checks with the
// provider before keeping it (`image.save_key`); a key typed can be tested first. The first key
// that works makes the pictures, Use moves them to another provider set up, and with nobody set up
// the page says pictures wait for one. Built from the provider cards Speech and Language use.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { ImageModelView, ImageView } from "../../../contract/generated";
import { AlreadyDone, answerOf, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { IMAGE_KEY, imageQuery } from "../../api/image";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { KeySheet } from "./key-sheet";
import { type KeyCheck, ProviderCard, ProviderList, type ProviderState } from "./provider-card";
import { SettingsFrame } from "./SettingsFrame";
import { Group, NOTE, NotReady } from "./settings-parts";

export function ImageTab() {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const read = useQuery(imageQuery(engine));
  const [busy, setBusy] = useState<string | null>(null);
  const [keying, setKeying] = useState<ImageModelView | null>(null);
  const view = read.data;
  if (!view)
    return (
      <SettingsFrame tab="image">
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      </SettingsFrame>
    );
  const shown = (next: ImageView) => queries.setQueryData(IMAGE_KEY, next);
  /** One change: the card's keys wait while it runs, and a refusal says why. */
  const change = async (
    id: string,
    call: Promise<ImageView | AlreadyDone>,
    done?: (next: ImageView) => void,
  ) => {
    setBusy(id);
    const changed = await attempt(call);
    setBusy(null);
    if (!changed.ok) return toast(reason(changed.error));
    // Done before, its answer gone: every page reads again (`onLanded`).
    if (changed.value instanceof AlreadyDone) return;
    shown(changed.value);
    done?.(changed.value);
  };
  const nameOf = (id: string | null) =>
    view.models.find((model) => model.id === id)?.provider.name ?? null;
  const test = async (model: ImageModelView, typed?: string): Promise<KeyCheck> =>
    engine.request("image.test_key", {
      provider: model.provider.id,
      ...(typed ? { key: typed } : {}),
    });
  return (
    <SettingsFrame tab="image">
      <Group
        title="With your key"
        anchor="image-providers"
        sub="Sent to the company you choose, which bills your account for each picture."
      >
        {view.chosen === null && (
          <p className={NOTE}>Nobody makes Atlas's pictures yet. Set up one of these to start.</p>
        )}
        <ProviderList label="Image providers">
          {view.models.map((model) => (
            <ProviderCard
              key={model.id}
              name={model.provider.name}
              detail={model.name}
              cost="your-key"
              where={{ kind: "sent", to: model.provider.name }}
              state={imageState(model, view.chosen)}
              busy={offline || busy === model.id}
              onSetup={() => setKeying(model)}
              onChange={() => setKeying(model)}
              onUse={() =>
                void change(model.id, engine.once("image.choose", { model: model.id }), () =>
                  toast(`Atlas makes pictures with ${model.provider.name} from now on.`),
                )
              }
              onTest={() => test(model)}
              onRemove={() =>
                void change(
                  model.id,
                  engine.once("image.remove_key", { provider: model.provider.id }),
                  (next) => toast(removed(model, nameOf(next.chosen))),
                )
              }
            />
          ))}
        </ProviderList>
      </Group>
      {keying && (
        <KeySheet
          provider={keying.provider.name}
          does={[
            `Atlas sends what you ask a picture of to ${keying.provider.name}, which bills your account.`,
            keying.cannot,
          ]
            .filter(Boolean)
            .join(" ")}
          keysAt={keying.provider.keys_at}
          saved={keying.provider.key_from !== null}
          testsTyped
          onSave={async (key) => {
            const checked = answerOf(
              await engine.once("image.save_key", { provider: keying.provider.id, key }),
            );
            shown(checked.image);
            return { works: checked.works, said: checked.said };
          }}
          onTest={(typed) => test(keying, typed)}
          onRemove={async () => {
            const next = answerOf(
              await engine.once("image.remove_key", { provider: keying.provider.id }),
            );
            shown(next);
            return removed(keying, nameOf(next.chosen));
          }}
          onClose={() => setKeying(null)}
        />
      )}
    </SettingsFrame>
  );
}

/** What removing a key says: whose pictures come next, if anyone's. */
function removed(model: ImageModelView, next: string | null): string {
  const gone = `Your ${model.provider.name} key is removed.`;
  if (next === model.provider.name) return gone;
  return next ? `${gone} ${next} makes Atlas's pictures again.` : gone;
}

/** What a provider's card offers: Set up until its key is there, then Use, or In use. */
export function imageState(model: ImageModelView, chosen: string | null): ProviderState {
  const keyFrom = model.provider.key_from;
  if (keyFrom === null) return { kind: "setup" };
  return model.id === chosen ? { kind: "chosen", keyFrom } : { kind: "ready", keyFrom };
}
