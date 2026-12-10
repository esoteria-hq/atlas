// Settings › Models › Embeddings: local ONNX embedding models, cloud providers, and fallback to
// the built-in static skill list when nothing is downloaded or configured.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type {
  CloudEmbeddingModelView,
  EmbeddingsView,
  LocalEmbeddingModelView,
} from "../../../contract/generated";
import { AlreadyDone, answerOf, reason } from "../../../shared/engine-client";
import { EMBEDDINGS_KEY, embeddingsQuery } from "../../api/embeddings";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { CUSTOM_VALUE, MODEL_INPUT, MODEL_SELECT } from "./model-fields";
import { BOX, Group, NotReady, notSaved, StatusDot } from "./settings-parts";

function formatBytes(bytes: number): string {
  const mb = Math.round(bytes / 1_000_000);
  return mb >= 1000 ? `${(mb / 1000).toFixed(1)} GB` : `${mb} MB`;
}

export function EmbeddingsPane() {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const read = useQuery(embeddingsQuery(engine));
  const [busy, setBusy] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const view = read.data;
  if (!view) return <NotReady failed={read.isError} onRetry={() => void read.refetch()} />;

  const settle = (next: EmbeddingsView) => queries.setQueryData(EMBEDDINGS_KEY, next);
  const act = async (
    id: string,
    call: Promise<EmbeddingsView | AlreadyDone>,
    done?: (next: EmbeddingsView) => void,
  ) => {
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

  const activeLocal =
    view.active_mode === "local" ? view.local.find((m) => m.id === view.chosen) : undefined;
  const activeCloud =
    view.active_mode === "cloud" ? view.cloud.find((m) => m.id === view.chosen) : undefined;
  const activeLabel = activeLocal
    ? `${activeLocal.name} · On this computer`
    : activeCloud
      ? `${activeCloud.provider.name} · ${activeCloud.model || activeCloud.name}`
      : "Built-in skill list (default)";

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-sheet bg-paper px-4 py-3 shadow-[inset_0_0_0_1px_var(--color-hair)]">
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-[11px] font-bold tracking-[0.03em] text-ink-3 uppercase">
            Active embeddings
          </span>
          <span className="truncate text-body font-medium text-ink">{activeLabel}</span>
          <span className="text-faint text-ink-3">
            {view.active_mode === "static"
              ? "Download a local model or connect a cloud provider to shrink chat prompts and improve skill matching."
              : "Matches the 15 most relevant skills per message instead of sending the full skill catalog."}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {view.active_mode !== "static" && (
            <Button
              size="sm"
              variant="quiet"
              disabled={offline || busy === "off"}
              onClick={() =>
                void act("off", engine.once("embeddings.choose", { model: "off" }), () =>
                  toast("Switched back to the built-in skill list."),
                )
              }
            >
              Use built-in list
            </Button>
          )}
          <StatusDot tone={view.active_mode === "static" ? "muted" : "ok"}>
            {view.active_mode === "static" ? "Fallback" : "Ready"}
          </StatusDot>
        </div>
      </div>

      <Group title="On this computer" sub="Free · Private" anchor="embeddings-local">
        <div className={BOX}>
          {view.local.map((model) => (
            <LocalEmbeddingRow
              key={model.id}
              model={model}
              active={view.active_mode === "local" && view.chosen === model.id}
              busy={offline || busy === model.id}
              onSelect={() =>
                void act(model.id, engine.once("embeddings.choose", { model: model.id }), () =>
                  toast(`Embeddings set to ${model.name}.`),
                )
              }
              onDownload={() =>
                void act(model.id, engine.once("embeddings.download", { model: model.id }))
              }
              onCancel={() =>
                void act(model.id, engine.once("embeddings.cancel", { model: model.id }))
              }
              onDelete={() =>
                void act(model.id, engine.once("embeddings.delete", { model: model.id }), () =>
                  toast(`Deleted ${model.name}.`),
                )
              }
            />
          ))}
        </div>
      </Group>

      <Group title="Cloud providers" anchor="embeddings-cloud">
        <div className={BOX}>
          {view.cloud.map((model) => (
            <CloudEmbeddingRow
              key={model.provider.id}
              model={model}
              active={view.active_mode === "cloud" && view.chosen === model.id}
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
    </>
  );
}

function LocalEmbeddingRow({
  model,
  active,
  busy,
  onSelect,
  onDownload,
  onCancel,
  onDelete,
}: {
  model: LocalEmbeddingModelView;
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
            {model.summary} · {formatBytes(model.bytes)}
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
            <span className="text-faint text-ink-3 tabular-nums">{pct}%</span>
            <Button size="sm" variant="quiet" disabled={busy} onClick={onCancel}>
              Cancel
            </Button>
          </>
        )}
      </div>
    </div>
  );
}

function CloudEmbeddingRow({
  model,
  active,
  open,
  onToggle,
  onClose,
  onUpdate,
}: {
  model: CloudEmbeddingModelView;
  active: boolean;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  onUpdate: (next: EmbeddingsView) => void;
}) {
  const connected = model.provider.key_from !== null;
  const currentModel = model.model || model.name;

  return (
    <div data-ui-anchor={`embeddings-${model.provider.id}`}>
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
        <CloudEmbeddingForm model={model} active={active} onClose={onClose} onUpdate={onUpdate} />
      )}
    </div>
  );
}

function CloudEmbeddingForm({
  model,
  active,
  onClose,
  onUpdate,
}: {
  model: CloudEmbeddingModelView;
  active: boolean;
  onClose: () => void;
  onUpdate: (next: EmbeddingsView) => void;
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
      engine.once("embeddings.save_key", {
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
    onUpdate(result.embeddings);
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
    const done = await attempt(engine.once("embeddings.choose", { model: model.id }));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else if (!(done.value instanceof AlreadyDone)) {
      onUpdate(done.value);
      toast(`Embeddings set to ${model.provider.name}.`);
      onClose();
    }
  };

  const disconnect = async () => {
    setBusy(true);
    const done = await attempt(
      engine.once("embeddings.remove_key", { provider: model.provider.id }),
    );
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
            aria-label={`${model.provider.name} embeddings key`}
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
            aria-label={`${model.provider.name} embeddings model`}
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
            aria-label={`${model.provider.name} custom embeddings model`}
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
