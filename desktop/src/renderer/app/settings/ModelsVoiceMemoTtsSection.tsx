// Settings › Models › Audio › Voice memos: local Kokoro-82M ONNX (free default), optional local
// OpenAI-compatible TTS server (Voicebox, Qwen3-TTS, Kokoro-FastAPI), and cloud Deepgram Aura-2.
import { ServiceMark } from "./ServiceMark";
import { type FormEvent, useState } from "react";
import type {
  LocalTtsModelView,
  LocalTtsServerView,
  SpeechView,
  TtsView,
} from "../../../contract/generated";
import { AlreadyDone, answerOf, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { CUSTOM_VALUE, MODEL_INPUT } from "./model-fields";
import { BOX, Group, StatusDot } from "./settings-parts";
import { FIELD_GROUP } from "../../components/ui/field";

function formatBytes(bytes: number): string {
  const mb = Math.round(bytes / 1_000_000);
  return mb >= 1000 ? `${(mb / 1000).toFixed(1)} GB` : `${mb} MB`;
}

export function VoiceMemoTtsSection({
  tts,
  offline,
  busy,
  onAct,
  onUpdate,
}: {
  tts: TtsView;
  offline: boolean;
  busy: string | null;
  onAct: (
    id: string,
    call: Promise<SpeechView | AlreadyDone>,
    done?: (next: SpeechView) => void,
  ) => Promise<void>;
  onUpdate: (next: SpeechView) => void;
}) {
  const engine = useEngine();
  const [serverOpen, setServerOpen] = useState(false);

  const sub =
    tts.chosen === "kokoro-82m-onnx"
      ? `Active: ${tts.local.name} · On this computer`
      : tts.chosen === "tts-server" && tts.server.model
        ? `Active: Local server · ${tts.server.model}`
        : `Active: ${tts.cloud.name}`;

  return (
    <Group title="Voice memos" sub={sub} anchor="voice-memos">
      <div className={BOX}>
        <LocalTtsRow
          model={tts.local}
          active={tts.chosen === tts.local.id}
          busy={offline || busy === `tts-${tts.local.id}`}
          onSelect={() =>
            void onAct(
              `tts-${tts.local.id}`,
              engine.once("speech.tts_choose", { model: tts.local.id }),
              () => toast(`Voice memos set to ${tts.local.name}.`),
            )
          }
          onDownload={() =>
            void onAct(
              `tts-${tts.local.id}`,
              engine.once("speech.tts_download", { model: tts.local.id }),
            )
          }
          onCancel={() =>
            void onAct(
              `tts-${tts.local.id}`,
              engine.once("speech.tts_cancel", { model: tts.local.id }),
            )
          }
          onDelete={() =>
            void onAct(
              `tts-${tts.local.id}`,
              engine.once("speech.tts_delete", { model: tts.local.id }),
              () => toast(`Deleted ${tts.local.name}.`),
            )
          }
        />
        <LocalTtsServerRow
          server={tts.server}
          active={tts.chosen === "tts-server"}
          open={serverOpen}
          onToggle={() => setServerOpen((prev) => !prev)}
          onClose={() => setServerOpen(false)}
          onUpdate={onUpdate}
        />
        <div
          data-ui-anchor="tts-deepgram"
          className="group flex flex-wrap items-center justify-between gap-3.5 px-4 py-3"
        >
          <ServiceMark name={tts.cloud.name.split(" ")[0] ?? tts.cloud.name} />
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="flex items-center gap-2 text-body font-medium text-ink">
              {tts.cloud.name}
              {tts.chosen === tts.cloud.id && <Chip tone="ok">Active</Chip>}
            </span>
            <span className="text-faint text-ink-3">
              {tts.cloud.available
                ? "Cloud voice · Uses your Deepgram key"
                : "Cloud voice · Add your Deepgram key below to enable"}
            </span>
          </div>
          <div className="flex items-center gap-2">
            {tts.cloud.available && tts.chosen !== tts.cloud.id && (
              <Button
                size="sm"
                disabled={offline || busy === "tts-deepgram"}
                onClick={() =>
                  void onAct(
                    "tts-deepgram",
                    engine.once("speech.tts_choose", { model: tts.cloud.id }),
                    () => toast(`Voice memos set to ${tts.cloud.name}.`),
                  )
                }
              >
                Set active
              </Button>
            )}
            {!tts.cloud.available && <StatusDot tone="muted">No key</StatusDot>}
          </div>
        </div>
      </div>
    </Group>
  );
}

function LocalTtsRow({
  model,
  active,
  busy,
  onSelect,
  onDownload,
  onCancel,
  onDelete,
}: {
  model: LocalTtsModelView;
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
    <div
      data-ui-anchor="tts-local-kokoro"
      className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
    >
      <button
        data-raw="row"
        type="button"
        disabled={busy || active}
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
            {model.summary} · {formatBytes(model.bytes)}
            {model.state === "installed" ? " · Installed" : " · Downloads on first memo"}
          </span>
        </span>
      </button>
      <div className="flex items-center gap-2">
        {!active && (
          <Button size="sm" disabled={busy} onClick={onSelect}>
            Use local
          </Button>
        )}
        {model.state === "installed" && (
          <Button size="sm" variant="quiet" disabled={busy} onClick={onDelete}>
            Delete
          </Button>
        )}
        {model.state === "missing" && (
          <Button size="sm" variant="quiet" disabled={busy} onClick={onDownload}>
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
      </div>
    </div>
  );
}

function LocalTtsServerRow({
  server,
  active,
  open,
  onToggle,
  onClose,
  onUpdate,
}: {
  server: LocalTtsServerView;
  active: boolean;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  onUpdate: (next: SpeechView) => void;
}) {
  const connected = Boolean(server.address && server.model);
  return (
    <div data-ui-anchor="tts-local-server">
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="group flex min-h-[56px] w-full items-center gap-3.5 px-4 py-2.5 text-left transition-colors hover:bg-paper"
      >
        <Icon name="computer" className="flex-none text-ink-2" />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="flex items-center gap-2 text-body font-medium text-ink">
            Local TTS server
            {active && <Chip tone="ok">Active</Chip>}
          </span>
          <span className="truncate text-faint text-ink-3">
            {connected
              ? `${server.model} · ${server.voice ?? "alloy"} · ${server.address}`
              : "Voicebox, Qwen3-TTS or local speech server"}
          </span>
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
        <LocalTtsServerForm server={server} active={active} onClose={onClose} onUpdate={onUpdate} />
      )}
    </div>
  );
}

function LocalTtsServerForm({
  server,
  active,
  onClose,
  onUpdate,
}: {
  server: LocalTtsServerView;
  active: boolean;
  onClose: () => void;
  onUpdate: (next: SpeechView) => void;
}) {
  const engine = useEngine();
  const offline = useOffline();
  const connected = Boolean(server.address && server.model);
  const options = Array.from(
    new Set([server.model ?? "", ...(server.models ?? [])].filter(Boolean)),
  );
  const [address, setAddress] = useState(server.address ?? "http://localhost:8000");
  const [selected, setSelected] = useState(server.model ?? options[0] ?? "tts-1");
  const [customModel, setCustomModel] = useState("");
  const [voice, setVoice] = useState(server.voice ?? "alloy");
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const effectiveModel = selected === CUSTOM_VALUE ? customModel.trim() : selected.trim();

  const save = async () => {
    if (!address.trim()) {
      setProblem("Enter your local TTS server address.");
      return;
    }
    if (!effectiveModel) {
      setProblem("Choose or enter a TTS model ID.");
      return;
    }
    if (!voice.trim()) {
      setProblem("Enter a voice name for your local TTS server.");
      return;
    }
    setBusy(true);
    setProblem(null);
    const done = await attempt(
      engine.once("speech.tts_save_server", {
        address: address.trim(),
        model: effectiveModel,
        voice: voice.trim(),
        ...(apiKey.trim() ? { key: apiKey.trim() } : {}),
      }),
    );
    setBusy(false);
    if (!done.ok) {
      setProblem(reason(done.error));
      return;
    }
    const result = answerOf(done.value);
    onUpdate(result.speech);
    if (!result.works) {
      setProblem(result.said);
      return;
    }
    toast(`Voice memos set to ${effectiveModel}.`);
    onClose();
  };

  const activate = async () => {
    setBusy(true);
    setProblem(null);
    const done = await attempt(engine.once("speech.tts_choose", { model: "tts-server" }));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else if (!(done.value instanceof AlreadyDone)) {
      onUpdate(done.value);
      toast("Voice memos set to local TTS server.");
      onClose();
    }
  };

  const disconnect = async () => {
    setBusy(true);
    const done = await attempt(engine.once("speech.tts_remove_server", {}));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else if (!(done.value instanceof AlreadyDone)) {
      onUpdate(done.value);
      toast("Disconnected local TTS server.");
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
          <span>Server address</span>
          <input
            aria-label="Local TTS server address"
            className={`${MODEL_INPUT} font-mono`}
            type="text"
            spellCheck={false}
            value={address}
            disabled={busy}
            placeholder="http://localhost:8000"
            onChange={(event) => setAddress(event.target.value)}
          />
        </label>
        <label className={FIELD_GROUP}>
          <span>TTS model</span>
          <Select
            className="w-full"
            size="sm"
            aria-label="Local TTS model"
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
            aria-label="Custom local TTS model"
            className={`${MODEL_INPUT} font-mono`}
            type="text"
            spellCheck={false}
            value={customModel}
            disabled={busy}
            placeholder="qwen3-tts"
            onChange={(event) => setCustomModel(event.target.value)}
          />
        </label>
      )}
      <div className="grid grid-cols-2 gap-3 max-[560px]:grid-cols-1">
        <label className={FIELD_GROUP}>
          <span>Voice name</span>
          <input
            aria-label="Local TTS voice"
            className={`${MODEL_INPUT} font-mono`}
            type="text"
            spellCheck={false}
            value={voice}
            disabled={busy}
            placeholder="alloy"
            onChange={(event) => setVoice(event.target.value)}
          />
        </label>
        <label className={FIELD_GROUP}>
          <span>API key (optional)</span>
          <input
            aria-label="Local TTS server key"
            className={`${MODEL_INPUT} font-mono`}
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={apiKey}
            disabled={busy}
            placeholder={server.key_from ? "Saved (paste to replace)" : "Leave blank for Voicebox"}
            onChange={(event) => setApiKey(event.target.value)}
          />
        </label>
      </div>
      {problem && (
        <p role="alert" className="m-0 text-faint text-ink-2">
          {problem}
        </p>
      )}
      <div className="flex items-center justify-between gap-2">
        <div>
          {connected && (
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
