// Settings › Models › Audio (Audio understanding): cloud and local native audio models for
// music, tone, emotion, and non-speech sound understanding.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { AudioModelView, AudioView, LocalAudioServerView } from "../../../contract/generated";
import { AlreadyDone, answerOf, reason } from "../../../shared/engine-client";
import { AUDIO_KEY, audioQuery } from "../../api/audio";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { CUSTOM_VALUE, MODEL_INPUT, MODEL_SELECT } from "./model-fields";
import { BOX, Group, StatusDot } from "./settings-parts";

export function AudioUnderstandingSection() {
  const engine = useEngine();
  const queries = useQueryClient();
  const read = useQuery(audioQuery(engine));
  const [openId, setOpenId] = useState<string | null>(null);
  const view = read.data;
  if (!view) return null;

  const settle = (next: AudioView) => queries.setQueryData(AUDIO_KEY, next);
  const activeCloud = view.models.find((m) => m.id === view.chosen) ?? null;
  const activeLocal =
    view.chosen?.startsWith("model-server:") && view.server.model ? view.server : null;
  const sub = activeCloud
    ? `Active: ${activeCloud.provider.name} · ${activeCloud.model || activeCloud.name}`
    : activeLocal
      ? `Active: Local server · ${activeLocal.model}`
      : "Music, tone & non-speech sound · optional";

  return (
    <Group title="Audio understanding" sub={sub} anchor="audio-understanding">
      <div className={BOX}>
        {view.models.map((model) => (
          <AudioProviderRow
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
        <LocalAudioServerRow
          server={view.server}
          active={Boolean(activeLocal)}
          open={openId === "model-server"}
          onToggle={() => setOpenId((prev) => (prev === "model-server" ? null : "model-server"))}
          onClose={() => setOpenId(null)}
          onUpdate={settle}
        />
      </div>
    </Group>
  );
}

function AudioProviderRow({
  model,
  active,
  open,
  onToggle,
  onClose,
  onUpdate,
}: {
  model: AudioModelView;
  active: boolean;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  onUpdate: (next: AudioView) => void;
}) {
  const connected = model.provider.key_from !== null;
  const currentModel = model.model || model.name;

  return (
    <div data-ui-anchor={`audio-${model.provider.id}`}>
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-paper"
      >
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="flex items-center gap-2 text-body font-medium text-ink">
            {model.provider.name}
            {active && <Chip tone="ok">Active</Chip>}
          </span>
          <span className="truncate text-faint text-ink-3">
            {connected ? currentModel : "Select model & API key"}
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
        <AudioProviderForm model={model} active={active} onClose={onClose} onUpdate={onUpdate} />
      )}
    </div>
  );
}

function AudioProviderForm({
  model,
  active,
  onClose,
  onUpdate,
}: {
  model: AudioModelView;
  active: boolean;
  onClose: () => void;
  onUpdate: (next: AudioView) => void;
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
      engine.once("audio.save_key", {
        provider: model.provider.id,
        ...(apiKey.trim() ? { key: apiKey.trim() } : {}),
        model: effectiveModel,
      }),
    );
    setBusy(false);
    if (!done.ok) {
      setProblem(reason(done.error));
      return;
    }
    const result = answerOf(done.value);
    onUpdate(result.audio);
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
    const done = await attempt(engine.once("audio.choose", { model: model.id }));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else if (!(done.value instanceof AlreadyDone)) {
      onUpdate(done.value);
      toast(`Audio model set to ${model.provider.name}.`);
      onClose();
    }
  };

  const disconnect = async () => {
    setBusy(true);
    const done = await attempt(engine.once("audio.remove_key", { provider: model.provider.id }));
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
        <label className="flex flex-col gap-1">
          <span className="flex items-center justify-between text-faint font-medium text-ink-3">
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
            aria-label={`${model.provider.name} audio key`}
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
        <label className="flex flex-col gap-1">
          <span className="text-faint font-medium text-ink-3">Model</span>
          <select
            aria-label={`${model.provider.name} audio model`}
            className={MODEL_SELECT}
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
          </select>
        </label>
      </div>
      {selected === CUSTOM_VALUE && (
        <label className="flex flex-col gap-1">
          <span className="text-faint font-medium text-ink-3">Custom model ID</span>
          <input
            aria-label={`${model.provider.name} custom audio model`}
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
      {model.cannot && <p className="m-0 text-faint text-ink-3">{model.cannot}</p>}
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

function LocalAudioServerRow({
  server,
  active,
  open,
  onToggle,
  onClose,
  onUpdate,
}: {
  server: LocalAudioServerView;
  active: boolean;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  onUpdate: (next: AudioView) => void;
}) {
  const connected = Boolean(server.address && server.model);
  return (
    <div data-ui-anchor="audio-local-server">
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-paper"
      >
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="flex items-center gap-2 text-body font-medium text-ink">
            Local server
            {active && <Chip tone="ok">Active</Chip>}
          </span>
          <span className="truncate text-faint text-ink-3">
            {connected
              ? `${server.model} · ${server.address}`
              : "Ollama, LM Studio, llama.cpp or vLLM"}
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
        <LocalAudioServerForm
          server={server}
          active={active}
          onClose={onClose}
          onUpdate={onUpdate}
        />
      )}
    </div>
  );
}

function LocalAudioServerForm({
  server,
  active,
  onClose,
  onUpdate,
}: {
  server: LocalAudioServerView;
  active: boolean;
  onClose: () => void;
  onUpdate: (next: AudioView) => void;
}) {
  const engine = useEngine();
  const offline = useOffline();
  const connected = Boolean(server.address && server.model);
  const options = Array.from(
    new Set([server.model ?? "", ...(server.models ?? [])].filter(Boolean)),
  );
  const [address, setAddress] = useState(server.address ?? "http://localhost:11434");
  const [selected, setSelected] = useState(server.model ?? options[0] ?? "");
  const [customModel, setCustomModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const effectiveModel = selected === CUSTOM_VALUE ? customModel.trim() : selected.trim();

  const save = async () => {
    if (!address.trim()) {
      setProblem("Enter your model server address.");
      return;
    }
    if (!effectiveModel) {
      setProblem("Choose or enter an audio model ID.");
      return;
    }
    setBusy(true);
    setProblem(null);
    const done = await attempt(
      engine.once("audio.save_server", {
        address: address.trim(),
        model: effectiveModel,
        ...(apiKey.trim() ? { key: apiKey.trim() } : {}),
      }),
    );
    setBusy(false);
    if (!done.ok) {
      setProblem(reason(done.error));
      return;
    }
    const result = answerOf(done.value);
    onUpdate(result.audio);
    if (!result.works) {
      setProblem(result.said);
      return;
    }
    toast(`Audio model set to ${effectiveModel}.`);
    onClose();
  };

  const activate = async () => {
    if (!server.model) return;
    setBusy(true);
    const done = await attempt(
      engine.once("audio.choose", { model: `model-server:${server.model}` }),
    );
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else if (!(done.value instanceof AlreadyDone)) {
      onUpdate(done.value);
      toast(`Audio model set to ${server.model}.`);
      onClose();
    }
  };

  const disconnect = async () => {
    setBusy(true);
    const done = await attempt(engine.once("audio.remove_server", {}));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else if (!(done.value instanceof AlreadyDone)) {
      onUpdate(done.value);
      toast("Disconnected local audio server.");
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
        <label className="flex flex-col gap-1">
          <span className="text-faint font-medium text-ink-3">Server address</span>
          <input
            aria-label="Local audio server address"
            className={`${MODEL_INPUT} font-mono`}
            type="text"
            spellCheck={false}
            value={address}
            disabled={busy}
            placeholder="http://localhost:11434"
            onChange={(event) => setAddress(event.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-faint font-medium text-ink-3">Audio model</span>
          <select
            aria-label="Local audio model"
            className={MODEL_SELECT}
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
          </select>
        </label>
      </div>
      {selected === CUSTOM_VALUE && (
        <label className="flex flex-col gap-1">
          <span className="text-faint font-medium text-ink-3">Custom model ID</span>
          <input
            aria-label="Custom local audio model"
            className={`${MODEL_INPUT} font-mono`}
            type="text"
            spellCheck={false}
            value={customModel}
            disabled={busy}
            placeholder="qwen2.5-omni:7b"
            onChange={(event) => setCustomModel(event.target.value)}
          />
        </label>
      )}
      <label className="flex flex-col gap-1">
        <span className="text-faint font-medium text-ink-3">API key (optional)</span>
        <input
          aria-label="Local audio server key"
          className={`${MODEL_INPUT} font-mono`}
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={apiKey}
          disabled={busy}
          placeholder={server.key_from ? "Saved (paste to replace)" : "Leave blank for Ollama"}
          onChange={(event) => setApiKey(event.target.value)}
        />
      </label>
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
