// Settings › Models › Image: image generation providers with selectable or custom models, each on a
// pasted key, or on one OpenRouter makes once the user signs in to it.
import { ServiceMark } from "./ServiceMark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { ImageCreditView, ImageModelView, ImageView } from "../../../contract/generated";
import { AlreadyDone, answerOf, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { IMAGE_KEY, imageQuery } from "../../api/image";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { connectWords, useConnectOpenRouter } from "../connectors";
import { CUSTOM_VALUE, MODEL_INPUT } from "./model-fields";
import { BOX, LIT, Group, NotReady, StatusDot } from "./settings-parts";
import { FIELD_GROUP } from "../../components/ui/field";

export function ImagePane() {
  const engine = useEngine();
  const queries = useQueryClient();
  const read = useQuery(imageQuery(engine));
  const [openId, setOpenId] = useState<string | null>(null);
  const { open: connect, connecting } = useConnectOpenRouter();
  const view = read.data;
  if (!view) return <NotReady failed={read.isError} onRetry={() => void read.refetch()} />;

  const settle = (next: ImageView) => queries.setQueryData(IMAGE_KEY, next);
  const active = view.models.find((m) => m.id === view.chosen) ?? null;
  const without = view.on_plan
    ? "Your ChatGPT plan makes the pictures"
    : view.draws
      ? "Atlas draws pictures itself, in code"
      : null;

  return (
    <>
      <div className={`${LIT} flex flex-wrap items-center justify-between gap-3 px-5 py-4`}>
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-meta text-ink-3">Active image model</span>
          <span className="truncate text-title font-medium text-ink">
            {active
              ? `${active.provider.name} · ${active.model || active.name}`
              : (without ?? "Not configured")}
          </span>
        </div>
        <StatusDot tone={active || without ? "ok" : "muted"}>
          {active ? "Connected" : without ? "On" : "Inactive"}
        </StatusDot>
      </div>
      {connecting}
      {view.credit && <CreditLine credit={view.credit} />}

      <Group title="Providers" anchor="image-providers">
        <div className={BOX}>
          {view.models.map((model) => (
            <ImageProviderRow
              key={model.provider.id}
              model={model}
              active={view.chosen === model.id}
              open={openId === model.provider.id}
              onToggle={() =>
                setOpenId((prev) => (prev === model.provider.id ? null : model.provider.id))
              }
              onClose={() => setOpenId(null)}
              onUpdate={settle}
              onSignIn={connect}
            />
          ))}
        </div>
      </Group>
    </>
  );
}

function CreditLine({ credit }: { credit: ImageCreditView }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="m-0 min-w-0 flex-1 text-meta text-ink-2">{credit.said}</p>
      <Button size="sm" variant="quiet" onClick={() => window.atlas.links.open(credit.at)}>
        {credit.key}
      </Button>
    </div>
  );
}

function ImageProviderRow({
  model,
  active,
  open,
  onToggle,
  onClose,
  onUpdate,
  onSignIn,
}: {
  model: ImageModelView;
  active: boolean;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  onUpdate: (next: ImageView) => void;
  onSignIn: () => void;
}) {
  const connected = model.provider.key_from !== null;
  const currentModel = model.model || model.name;

  return (
    <div data-ui-anchor={`image-${model.provider.id}`}>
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
          <span className="truncate text-faint text-ink-3">
            {connected
              ? currentModel
              : model.provider.sign_in
                ? `Sign in or paste a key · ${model.price}`
                : "Paste a key"}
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
        <ImageProviderForm
          model={model}
          active={active}
          onClose={onClose}
          onUpdate={onUpdate}
          onSignIn={onSignIn}
        />
      )}
    </div>
  );
}

function ImageProviderForm({
  model,
  active,
  onClose,
  onUpdate,
  onSignIn,
}: {
  model: ImageModelView;
  active: boolean;
  onClose: () => void;
  onUpdate: (next: ImageView) => void;
  onSignIn: () => void;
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

  const signsIn = !connected && Boolean(model.provider.sign_in);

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
      engine.once("image.save_key", {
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
    onUpdate(result.image);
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
    const done = await attempt(engine.once("image.choose", { model: model.id }));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else if (!(done.value instanceof AlreadyDone)) {
      onUpdate(done.value);
      toast(`Image model set to ${model.provider.name}.`);
      onClose();
    }
  };

  const disconnect = async () => {
    setBusy(true);
    const done = await attempt(engine.once("image.remove_key", { provider: model.provider.id }));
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
      {signsIn && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="m-0 min-w-0 flex-1 text-meta text-ink-2">
            Sign in and {model.provider.name} makes Atlas a key. Or paste one of your own below.
          </p>
          <Button
            type="button"
            size="sm"
            variant={apiKey.trim() ? "quiet" : "primary"}
            disabled={busy || offline}
            onClick={onSignIn}
          >
            {connectWords(model)}
          </Button>
        </div>
      )}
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
            aria-label={`${model.provider.name} image key`}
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
            aria-label={`${model.provider.name} image model`}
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
            aria-label={`${model.provider.name} custom image model`}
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
          <Button
            type="submit"
            size="sm"
            variant={signsIn && !apiKey.trim() ? "quiet" : "primary"}
            disabled={busy || offline}
          >
            {busy ? "Checking…" : connected || signsIn ? "Save" : "Connect"}
          </Button>
        </div>
      </div>
    </form>
  );
}
