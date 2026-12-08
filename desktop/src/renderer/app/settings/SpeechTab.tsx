// Settings › Speech: what Atlas hears the user with, for Dictate, Compose, recordings and videos
// sent in chat, and meetings. On this computer: the local models, free, English only first, then
// those that hear many languages, each downloaded here with its progress. With your key: the
// cloud services, each set up by pasting the user's own key, which the engine tries on a short
// clip before keeping it (`speech.save_key`). The chosen one has a check; a choice holds from the
// next press, with no restart. Built from the shared provider cards and key sheet.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type {
  CloudSpeechModelView,
  LocalSpeechModelView,
  SpeechView,
} from "../../../contract/generated";
import { AlreadyDone, answerOf, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { SPEECH_KEY, speechQuery } from "../../api/speech";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { KeySheet } from "./key-sheet";
import { type KeyCheck, ProviderCard, ProviderList, type ProviderState } from "./provider-card";
import { SettingsFrame } from "./SettingsPage";
import { Group, NotReady, notSaved } from "./settings-parts";

export function SpeechTab() {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const read = useQuery(speechQuery(engine));
  const [busy, setBusy] = useState<string | null>(null);
  const [keying, setKeying] = useState<CloudSpeechModelView | null>(null);
  const view = read.data;
  if (!view)
    return (
      <SettingsFrame tab="speech">
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      </SettingsFrame>
    );
  const shown = (next: SpeechView) => queries.setQueryData(SPEECH_KEY, next);
  /** One change: the model's keys wait while it runs, and a refusal says why. */
  const change = async (
    id: string,
    call: Promise<SpeechView | AlreadyDone>,
    done?: (next: SpeechView) => void,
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
  const nameOf = (id: string) =>
    [...view.local, ...view.cloud].find((model) => model.id === id)?.name ?? "";
  const use = (id: string, name: string) =>
    void change(id, engine.once("speech.choose", { model: id }), () =>
      toast(`Atlas listens with ${name} from your next press.`),
    );
  const keyCheck = async (
    call: Promise<{ works: boolean; said: string; speech: SpeechView } | AlreadyDone>,
  ): Promise<KeyCheck> => {
    const done = await attempt(call);
    if (!done.ok) return { works: false, said: notSaved(done.error, { refusals: true }) };
    const checked = answerOf(done.value);
    shown(checked.speech);
    return { works: checked.works, said: checked.said };
  };
  const english = view.local.filter((model) => model.languages === "english");
  const many = view.local.filter((model) => model.languages === "multilingual");
  const local = (model: LocalSpeechModelView) => (
    <ProviderCard
      key={model.id}
      name={model.name}
      detail={model.languages_said}
      cost="free"
      where={{ kind: "this-computer" }}
      state={localState(model, view.chosen)}
      selectionNote={
        model.id === view.chosen && model.state !== "installed" ? "Selected for speech" : undefined
      }
      busy={offline || busy === model.id}
      onDownload={() => void change(model.id, engine.once("speech.download", { model: model.id }))}
      onCancel={() => void change(model.id, engine.once("speech.cancel", { model: model.id }))}
      onUse={() => use(model.id, model.name)}
      onRemove={() =>
        void change(model.id, engine.once("speech.delete", { model: model.id }), () =>
          toast(`${model.name} is deleted from this computer.`),
        )
      }
    />
  );
  return (
    <SettingsFrame tab="speech">
      <Group
        title="On this computer"
        sub="Free. What you say never leaves it."
        anchor="on-this-computer"
      >
        <ProviderList label="English only">{english.map(local)}</ProviderList>
        <ProviderList label="Many languages">{many.map(local)}</ProviderList>
      </Group>
      <Group
        title="With your key"
        sub="Sent to the company you choose, which bills your account."
        anchor="with-your-key"
      >
        <ProviderList label="Cloud services">
          {view.cloud.map((model) => (
            <ProviderCard
              key={model.id}
              name={model.provider.name}
              detail={model.name}
              cost="your-key"
              where={{ kind: "sent", to: model.provider.name }}
              state={cloudState(model, view.chosen)}
              busy={offline || busy === model.id}
              onSetup={() => setKeying(model)}
              onChange={model.provider.key_from === "key_file" ? () => setKeying(model) : undefined}
              onUse={() => use(model.id, model.provider.name)}
              onTest={() =>
                keyCheck(engine.once("speech.test_key", { provider: model.provider.id }))
              }
              onRemove={() =>
                void change(
                  model.id,
                  engine.once("speech.remove_key", { provider: model.provider.id }),
                  (next) =>
                    toast(
                      next.chosen === view.chosen
                        ? `Your ${model.provider.name} key is removed.`
                        : `Your ${model.provider.name} key is removed. Atlas listens with ${nameOf(next.chosen)} again.`,
                    ),
                )
              }
            />
          ))}
        </ProviderList>
      </Group>
      {keying && (
        <KeySheet
          provider={keying.provider.name}
          does={`Atlas sends what you say to ${keying.provider.name}, which bills your account.`}
          keysAt={keying.provider.keys_at}
          saved={keying.provider.key_from !== null}
          onSave={(key) =>
            keyCheck(engine.once("speech.save_key", { provider: keying.provider.id, key }))
          }
          onTest={() => keyCheck(engine.once("speech.test_key", { provider: keying.provider.id }))}
          onRemove={async () => {
            const next = answerOf(
              await engine.once("speech.remove_key", { provider: keying.provider.id }),
            );
            shown(next);
            return next.chosen === view.chosen
              ? `Your ${keying.provider.name} key is removed.`
              : `Your ${keying.provider.name} key is removed. Atlas listens with ${nameOf(next.chosen)} again.`;
          }}
          onClose={() => setKeying(null)}
        />
      )}
    </SettingsFrame>
  );
}

/** What a local model's card offers: Use once it is here, its download while it runs. */
export function localState(model: LocalSpeechModelView, chosen: string): ProviderState {
  if (model.id === chosen && model.state === "installed") return { kind: "chosen" };
  switch (model.state) {
    case "installed":
      return { kind: "ready" };
    case "downloading":
      return {
        kind: "downloading",
        received: model.received ?? 0,
        total: model.total ?? model.bytes,
      };
    case "failed":
      return {
        kind: "failed",
        said: "The download didn't finish. Check the connection and retry.",
      };
    case "unsupported":
      return { kind: "unsupported", said: "Runs on a Mac, or on Linux." };
    case "missing":
      return { kind: "download", bytes: model.bytes };
  }
}

/** What a cloud service's card offers: Set up until its key is there, then Use. */
export function cloudState(model: CloudSpeechModelView, chosen: string): ProviderState {
  const keyFrom = model.provider.key_from;
  if (keyFrom === null) return { kind: "setup" };
  return model.id === chosen ? { kind: "chosen", keyFrom } : { kind: "ready", keyFrom };
}
