// Settings › Models › Speech: local on-device speech models and cloud speech providers.
import { ServiceMark } from "./ServiceMark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type {
  CloudSpeechModelView,
  LocalSpeechModelView,
  SpeechView,
} from "../../../contract/generated";
import { AlreadyDone, answerOf, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { SPEECH_KEY, speechQuery } from "../../api/speech";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { CUSTOM_VALUE, MODEL_INPUT } from "./model-fields";
import { AudioUnderstandingSection } from "./ModelsAudioUnderstandingSection";
import { VoiceMemoTtsSection } from "./ModelsVoiceMemoTtsSection";
import { BOX, LIT, Group, NotReady, notSaved, StatusDot } from "./settings-parts";
import { FIELD_GROUP } from "../../components/ui/field";

function formatBytes(bytes: number): string {
  const mb = Math.round(bytes / 1_000_000);
  return mb >= 1000 ? `${(mb / 1000).toFixed(1)} GB` : `${mb} MB`;
}

export function SpeechPane() {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const read = useQuery(speechQuery(engine));
  const [busy, setBusy] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const view = read.data;
  if (!view) return <NotReady failed={read.isError} onRetry={() => void read.refetch()} />;

  const settle = (next: SpeechView) => queries.setQueryData(SPEECH_KEY, next);
  const act = async (
    id: string,
    call: Promise<SpeechView | AlreadyDone>,
    done?: (next: SpeechView) => void,
  ): Promise<void> => {
    setBusy(id);
    const res = await attempt(call);
    setBusy(null);
    if (!res.ok) {
      toast(reason(res.error));
      return;
    }
    if (res.value instanceof AlreadyDone) return;
    settle(res.value);
    done?.(res.value);
  };

  const activeLocal = view.local.find((m) => m.id === view.chosen);
  const activeCloud = view.cloud.find((m) => m.id === view.chosen);
  const activeLabel = activeLocal
    ? `${activeLocal.name} · On this computer`
    : activeCloud
      ? `${activeCloud.provider.name} · ${activeCloud.model || activeCloud.name}`
      : "None";

  return (
    <>
      <div className={`${LIT} flex flex-wrap items-center justify-between gap-3 px-5 py-4`}>
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-meta text-ink-3">Active speech</span>
          <span className="truncate text-title font-medium text-ink">{activeLabel}</span>
        </div>
        <StatusDot tone="ok">Ready</StatusDot>
      </div>

      <VoiceAndLanguageSection
        view={view}
        offline={offline}
        busy={busy}
        onSaveLanguage={(language, label) =>
          void act("prefs-language", engine.once("speech.set_preferences", { language }), () =>
            toast(`Speech language set to ${label}.`),
          )
        }
        onSaveVoice={(voice, label) =>
          void act("prefs-voice", engine.once("speech.set_preferences", { voice }), () =>
            toast(`Voice memo voice set to ${label}.`),
          )
        }
      />

      {view.tts && (
        <VoiceMemoTtsSection
          tts={view.tts}
          offline={offline}
          busy={busy}
          onAct={act}
          onUpdate={settle}
        />
      )}

      <Group title="On this computer" sub="Free · Private" anchor="on-this-computer">
        <div className={BOX}>
          {view.local.map((model) => (
            <LocalSpeechRow
              key={model.id}
              model={model}
              active={view.chosen === model.id && model.state === "installed"}
              busy={offline || busy === model.id}
              onSelect={() =>
                void act(model.id, engine.once("speech.choose", { model: model.id }), () =>
                  toast(`Speech set to ${model.name}.`),
                )
              }
              onDownload={() =>
                void act(model.id, engine.once("speech.download", { model: model.id }))
              }
              onCancel={() => void act(model.id, engine.once("speech.cancel", { model: model.id }))}
              onDelete={() =>
                void act(model.id, engine.once("speech.delete", { model: model.id }), () =>
                  toast(`Deleted ${model.name}.`),
                )
              }
            />
          ))}
        </div>
      </Group>

      <Group title="Cloud providers" anchor="with-your-key">
        <div className={BOX}>
          {view.cloud.map((model) => (
            <CloudSpeechRow
              key={model.provider.id}
              model={model}
              active={view.chosen === model.id}
              open={openId === model.provider.id}
              onToggle={() =>
                setOpenId((prev) => (prev === model.provider.id ? null : model.provider.id))
              }
              onClose={() => setOpenId(null)}
              onUpdate={settle}
            />
          ))}
        </div>
      </Group>

      <AudioUnderstandingSection />
    </>
  );
}

function VoiceAndLanguageSection({
  view,
  offline,
  busy,
  onSaveLanguage,
  onSaveVoice,
}: {
  view: SpeechView;
  offline: boolean;
  busy: string | null;
  onSaveLanguage: (language: string, label: string) => void;
  onSaveVoice: (voice: string, label: string) => void;
}) {
  const ttsChosen = view.tts?.chosen;
  const voiceSubtitle =
    ttsChosen === "tts-server"
      ? `Spoken through your local TTS server (${view.tts?.server.model ?? "custom"}).`
      : ttsChosen === "deepgram-aura-2"
        ? "Spoken with Deepgram Aura-2."
        : "Spoken locally on this computer with Kokoro 82M (free & private).";
  const voiceOptions =
    ttsChosen === "deepgram-aura-2"
      ? (view.tts?.cloud.voices ?? view.voices ?? [])
      : (view.tts?.local.voices ?? view.voices ?? []);

  return (
    <Group title="Voice and language" anchor="voice-and-language">
      <div className={BOX}>
        <div className="group flex min-h-[60px] items-center justify-between gap-4 px-4 py-3">
          <Icon name="globe" className="flex-none text-ink-2" />
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <label htmlFor="speech-language-select" className="text-body font-medium text-ink">
              Speech language
            </label>
            <span className="text-faint text-ink-3">
              Auto-detect hears every language, on local multilingual and cloud speech.
            </span>
          </div>
          <Select
            className="w-56 flex-none"
            size="sm"
            id="speech-language-select"
            aria-label="Speech language"
            value={view.language ?? "en"}
            disabled={offline || busy === "prefs-language"}
            onChange={(event) => {
              const next = event.target.value;
              const label = view.languages?.find((item) => item.code === next)?.name ?? next;
              onSaveLanguage(next, label);
            }}
          >
            {(view.languages ?? []).map((item) => (
              <option key={item.code} value={item.code}>
                {item.name}
              </option>
            ))}
          </Select>
        </div>
        <div className="group flex min-h-[60px] items-center justify-between gap-4 px-4 py-3">
          <Icon name="wave" className="flex-none text-ink-2" />
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <label htmlFor="speech-voice-select" className="text-body font-medium text-ink">
              Voice memo voice
            </label>
            <span className="text-faint text-ink-3">{voiceSubtitle}</span>
          </div>
          {ttsChosen === "tts-server" ? (
            <span className="truncate font-mono text-faint text-ink-2">
              {view.tts?.server.voice ?? view.voice}
            </span>
          ) : (
            <Select
              className="w-56 flex-none"
              size="sm"
              id="speech-voice-select"
              aria-label="Voice memo voice"
              value={view.voice ?? "af_heart"}
              disabled={offline || busy === "prefs-voice"}
              onChange={(event) => {
                const next = event.target.value;
                const label = voiceOptions.find((item) => item.id === next)?.name ?? next;
                onSaveVoice(next, label);
              }}
            >
              {voiceOptions.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} · {item.note.split(" · ")[0]}
                </option>
              ))}
            </Select>
          )}
        </div>
      </div>
    </Group>
  );
}

function LocalSpeechRow({
  model,
  active,
  busy,
  onSelect,
  onDownload,
  onCancel,
  onDelete,
}: {
  model: LocalSpeechModelView;
  active: boolean;
  busy: boolean;
  onSelect: () => void;
  onDownload: () => void;
  onCancel: () => void;
  onDelete: () => void;
}) {
  const pct =
    model.state === "downloading" && model.total
      ? Math.min(100, Math.round(((model.received ?? 0) / model.total) * 100))
      : 0;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <button
        data-raw="row"
        type="button"
        disabled={busy || model.state !== "installed" || active}
        onClick={onSelect}
        className="flex min-w-0 flex-1 items-center gap-3 border-0 bg-transparent p-0 text-left disabled:cursor-default"
      >
        <span
          aria-hidden="true"
          className={cn(
            "flex size-4 flex-none items-center justify-center rounded-full border-[1.5px]",
            active ? "border-ink" : "border-ink-4",
          )}
        >
          {active && <span className="size-2 rounded-full bg-ink" />}
        </span>
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="flex items-center gap-2 text-body font-medium text-ink">
            {model.name}
            {active && <Chip tone="ok">Active</Chip>}
          </span>
          <span className="text-faint text-ink-3">
            {model.languages_said} · {formatBytes(model.bytes)}
          </span>
        </span>
      </button>
      <div className="flex items-center gap-2">
        {model.state === "installed" && !active && (
          <>
            <Button size="sm" disabled={busy} onClick={onSelect}>
              Select
            </Button>
            <Button size="sm" variant="quiet" disabled={busy} onClick={onDelete}>
              Delete
            </Button>
          </>
        )}
        {model.state === "missing" && (
          <Button size="sm" disabled={busy} onClick={onDownload}>
            Download
          </Button>
        )}
        {model.state === "failed" && (
          <Button size="sm" disabled={busy} onClick={onDownload}>
            Retry
          </Button>
        )}
        {model.state === "downloading" && (
          <>
            <span className="text-faint text-ink-3">{pct}%</span>
            <Button size="sm" variant="quiet" disabled={busy} onClick={onCancel}>
              Cancel
            </Button>
          </>
        )}
        {model.state === "unsupported" && (
          <span className="text-faint text-ink-3">Mac &amp; Linux only</span>
        )}
      </div>
    </div>
  );
}

function CloudSpeechRow({
  model,
  active,
  open,
  onToggle,
  onClose,
  onUpdate,
}: {
  model: CloudSpeechModelView;
  active: boolean;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  onUpdate: (next: SpeechView) => void;
}) {
  const connected = model.provider.key_from !== null;
  const currentModel = model.model || model.name;

  return (
    <div data-ui-anchor={`speech-${model.provider.id}`}>
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="group flex min-h-[56px] w-full items-center gap-3.5 px-4 py-2.5 text-left transition-colors hover:bg-paper"
      >
        <ServiceMark name={model.provider.name} />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="flex items-center gap-2 text-body font-medium text-ink">
            {model.provider.name}
            {active && <Chip tone="ok">Active</Chip>}
          </span>
          {connected && <span className="truncate text-faint text-ink-3">{currentModel}</span>}
        </span>
        <span className="flex flex-none items-center gap-2.5">
          <StatusDot tone={connected ? "ok" : "muted"}>
            {connected ? "Connected" : "Connect"}
          </StatusDot>
          <Icon
            name="chev"
            size="xs"
            className={cn("text-ink-4 transition-transform", open && "rotate-90")}
          />
        </span>
      </button>
      {open && (
        <CloudSpeechForm model={model} active={active} onClose={onClose} onUpdate={onUpdate} />
      )}
    </div>
  );
}

function CloudSpeechForm({
  model,
  active,
  onClose,
  onUpdate,
}: {
  model: CloudSpeechModelView;
  active: boolean;
  onClose: () => void;
  onUpdate: (next: SpeechView) => void;
}) {
  const engine = useEngine();
  const offline = useOffline();
  const connected = model.provider.key_from !== null;
  const currentModel = model.model || model.name;
  const options = Array.from(new Set([currentModel, ...(model.models ?? [])].filter(Boolean)));
  const [apiKey, setApiKey] = useState("");
  const [selected, setSelected] = useState(currentModel);
  const [customModel, setCustomModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const effectiveModel = selected === CUSTOM_VALUE ? customModel.trim() : selected.trim();

  const save = async () => {
    if (!connected && !apiKey.trim()) {
      setProblem(`Paste your ${model.provider.name} API key.`);
      return;
    }
    if (!effectiveModel) {
      setProblem("Choose or enter a model ID.");
      return;
    }
    setBusy(true);
    setProblem(null);
    const done = await attempt(
      engine.once("speech.save_key", {
        provider: model.provider.id,
        ...(apiKey.trim() ? { key: apiKey.trim() } : {}),
        model: effectiveModel,
      }),
    );
    setBusy(false);
    if (!done.ok) {
      setProblem(notSaved(done.error, { refusals: true }));
      return;
    }
    const result = answerOf(done.value);
    onUpdate(result.speech);
    if (!result.works) {
      setProblem(result.said);
      return;
    }
    toast(`Connected ${model.provider.name} (${effectiveModel}).`);
    onClose();
  };

  const activate = async () => {
    setBusy(true);
    setProblem(null);
    const done = await attempt(engine.once("speech.choose", { model: model.id }));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else if (!(done.value instanceof AlreadyDone)) {
      onUpdate(done.value);
      toast(`Speech set to ${model.provider.name}.`);
      onClose();
    }
  };

  const disconnect = async () => {
    setBusy(true);
    const done = await attempt(engine.once("speech.remove_key", { provider: model.provider.id }));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else if (!(done.value instanceof AlreadyDone)) {
      onUpdate(done.value);
      toast(`Disconnected ${model.provider.name}.`);
      onClose();
    }
  };

  return (
    <form
      autoComplete="off"
      className="flex flex-col gap-3 border-t border-hair-2 bg-paper px-4 py-3.5"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        void save();
      }}
    >
      <div className="grid grid-cols-2 gap-3 max-[560px]:grid-cols-1">
        <label className={FIELD_GROUP}>
          <span className="flex items-center justify-between">
            <span>API key</span>
            <button
              data-raw="word"
              type="button"
              className="cursor-pointer border-0 bg-transparent p-0 text-faint font-normal text-ink-3 underline hover:text-ink"
              onClick={() => window.atlas.links.open(model.provider.keys_at)}
            >
              Get key
            </button>
          </span>
          <input
            aria-label={`${model.provider.name} speech key`}
            className={`${MODEL_INPUT} font-mono`}
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={apiKey}
            disabled={busy}
            placeholder={
              connected ? "Saved (paste to replace)" : `Paste ${model.provider.name} key`
            }
            onChange={(event) => setApiKey(event.target.value)}
          />
        </label>
        <label className={FIELD_GROUP}>
          <span>Model</span>
          <Select
            className="w-full"
            size="sm"
            aria-label={`${model.provider.name} speech model`}
            value={selected}
            disabled={busy}
            onChange={(event) => setSelected(event.target.value)}
          >
            {options.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
            <option value={CUSTOM_VALUE}>Custom model ID…</option>
          </Select>
        </label>
      </div>
      {selected === CUSTOM_VALUE && (
        <label className={FIELD_GROUP}>
          <span>Custom model ID</span>
          <input
            aria-label={`${model.provider.name} custom speech model`}
            className={`${MODEL_INPUT} font-mono`}
            type="text"
            spellCheck={false}
            value={customModel}
            disabled={busy}
            placeholder="Type any model ID"
            onChange={(event) => setCustomModel(event.target.value)}
          />
        </label>
      )}
      {problem && (
        <p role="alert" className="m-0 text-faint text-ink-2">
          {problem}
        </p>
      )}
      <div className="flex items-center justify-between gap-2">
        <div>
          {model.provider.key_from === "key_file" && (
            <Button
              type="button"
              size="sm"
              variant="quiet"
              disabled={busy || offline}
              onClick={() => void disconnect()}
            >
              Disconnect
            </Button>
          )}
        </div>
        <div className="flex items-center gap-2">
          {connected && !active && (
            <Button
              type="button"
              size="sm"
              disabled={busy || offline}
              onClick={() => void activate()}
            >
              Set active
            </Button>
          )}
          <Button type="submit" size="sm" variant="primary" disabled={busy || offline}>
            {busy ? "Checking…" : connected ? "Save" : "Connect"}
          </Button>
        </div>
      </div>
    </form>
  );
}
