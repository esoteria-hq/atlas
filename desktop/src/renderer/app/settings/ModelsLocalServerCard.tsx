// Settings › Models › Language: local model server card and usage summary.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { ModelKeyView, ModelProviderView } from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import {
  localServersQuery,
  MODEL_KEY,
  type ModelsAsked,
  modelListQuery,
  profileCostsQuery,
} from "../../api/model-key";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { useTimer } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { typedAddress } from "./KeyForm";
import { CUSTOM_VALUE, MODEL_INPUT } from "./model-fields";
import { Commands, Group, Row, ROWS, StatusDot } from "./settings-parts";
import { FIELD_GROUP } from "../../components/ui/field";

export function LocalServerRow({
  shown,
  provider,
  open,
  onToggle,
  onClose,
}: {
  shown: ModelKeyView;
  provider: ModelProviderView;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
}) {
  const saved = shown.provider === "model-server";
  const active = saved && shown.use === "own-key";
  const savedAddress = saved && shown.address ? typedAddress(shown.address) : "";

  return (
    <div data-ui-anchor="own-model">
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="group flex min-h-[56px] w-full items-center gap-3.5 px-4 py-2.5 text-left transition-colors hover:bg-paper"
      >
        <span className="grid size-8 flex-none place-items-center text-ink-2">
          <Icon name="computer" />
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="flex items-center gap-2 text-body font-medium text-ink">
            Local server
            {active && <Chip tone="ok">Active</Chip>}
          </span>
          <span className="truncate text-faint text-ink-3">
            {saved && shown.model
              ? `${shown.model} · ${savedAddress}`
              : "Ollama, LM Studio, llama.cpp or vLLM"}
          </span>
        </span>
        <span className="flex flex-none items-center gap-2.5">
          <StatusDot tone={saved ? "ok" : "muted"}>{saved ? "Connected" : "Connect"}</StatusDot>
          <Icon
            name="chev"
            size="xs"
            className={cn("text-ink-4 transition-transform", open && "rotate-90")}
          />
        </span>
      </button>
      {open && <LocalServerForm shown={shown} provider={provider} onClose={onClose} />}
    </div>
  );
}

function LocalServerForm({
  shown,
  provider,
  onClose,
}: {
  shown: ModelKeyView;
  provider: ModelProviderView;
  onClose: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const saved = shown.provider === "model-server";
  const savedAddress = saved && shown.address ? typedAddress(shown.address) : "";
  const initialModel = saved && shown.model ? shown.model : (provider.models[0] ?? "");
  const [address, setAddress] = useState(savedAddress);
  const [apiKey, setApiKey] = useState("");
  const [selected, setSelected] = useState(initialModel);
  const [customModel, setCustomModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [asked, setAsked] = useState<ModelsAsked>({ key: "", address: savedAddress, asked: 0 });
  const settle = useTimer();

  const detected = useQuery({
    ...localServersQuery(engine),
    enabled: shown.plan === null,
  }).data?.servers;

  const list = useQuery({
    ...modelListQuery({ engine, provider: "model-server", asked, server: true }),
    enabled: asked.address !== "",
  });

  const fetched = list.data?.models.map((m) => m.name) ?? [];
  const options = Array.from(
    new Set([...(initialModel ? [initialModel] : []), ...fetched, ...provider.models]),
  );
  const effectiveModel = selected === CUSTOM_VALUE ? customModel.trim() : selected.trim();

  const save = async () => {
    if (!address.trim() || !effectiveModel) {
      setProblem("Enter a server URL and model.");
      return;
    }
    setBusy(true);
    setProblem(null);
    const done = await attempt(
      engine.once("model_key.save", {
        provider: "model-server",
        model: effectiveModel,
        address: address.trim(),
        key: apiKey.trim() || (saved && address.trim() === savedAddress ? null : ""),
      }),
    );
    setBusy(false);
    if (!done.ok) {
      setProblem(reason(done.error));
      return;
    }
    if (done.value instanceof AlreadyDone) void queries.invalidateQueries({ queryKey: MODEL_KEY });
    else queries.setQueryData(MODEL_KEY, done.value);
    toast(`Connected local model (${effectiveModel}).`);
    onClose();
  };

  const disconnect = async () => {
    setBusy(true);
    const done = await attempt(engine.once("model_key.remove", {}));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else {
      if (done.value instanceof AlreadyDone)
        void queries.invalidateQueries({ queryKey: MODEL_KEY });
      else queries.setQueryData(MODEL_KEY, done.value);
      toast("Disconnected local server.");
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
      {detected && detected.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          {detected.map((srv) => (
            <Button
              key={srv.address}
              type="button"
              size="sm"
              variant="quiet"
              onClick={() => {
                setAddress(srv.address);
                if (srv.models[0]) setSelected(srv.models[0]);
                setAsked((prev) => ({ key: apiKey, address: srv.address, asked: prev.asked + 1 }));
              }}
            >
              {srv.name} · {srv.models.length}
            </Button>
          ))}
        </div>
      )}
      <div className="grid grid-cols-2 gap-3 max-[560px]:grid-cols-1">
        <label className={FIELD_GROUP}>
          <span>Server URL</span>
          <input
            aria-label="Server URL"
            className={`${MODEL_INPUT} font-mono`}
            type="text"
            spellCheck={false}
            value={address}
            disabled={busy}
            placeholder="http://localhost:11434"
            onChange={(event) => {
              const next = event.target.value;
              setAddress(next);
              settle.start(500, () =>
                setAsked((prev) => ({ key: apiKey, address: next.trim(), asked: prev.asked + 1 })),
              );
            }}
          />
        </label>
        <label className={FIELD_GROUP}>
          <span>Model</span>
          <Select
            className="w-full"
            size="sm"
            aria-label="Local model"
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
            aria-label="Local custom model"
            className={`${MODEL_INPUT} font-mono`}
            type="text"
            spellCheck={false}
            value={customModel}
            disabled={busy}
            placeholder="qwen3:32b"
            onChange={(event) => setCustomModel(event.target.value)}
          />
        </label>
      )}
      <label className={FIELD_GROUP}>
        <span>API key (optional)</span>
        <input
          aria-label="Local server key"
          className={`${MODEL_INPUT} font-mono`}
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={apiKey}
          disabled={busy}
          placeholder="Only if your server requires one"
          onChange={(event) => setApiKey(event.target.value)}
        />
      </label>
      {problem && (
        <p role="alert" className="m-0 text-faint text-ink-2">
          <Commands words={problem} />
        </p>
      )}
      <div className="flex items-center justify-between gap-2">
        <div>
          {saved && (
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
        <Button type="submit" size="sm" variant="primary" disabled={busy || offline}>
          {busy ? "Checking…" : saved ? "Save" : "Connect"}
        </Button>
      </div>
    </form>
  );
}

export function UsageSummary() {
  const engine = useEngine();
  const data = useQuery(profileCostsQuery(engine)).data;
  if (!data) return null;
  const input = data.input_tokens ?? 0;
  const output = data.output_tokens ?? 0;
  const cached = data.cached_tokens ?? 0;
  const total = input + output;
  if (total === 0 && data.model_billed_usd === 0) return null;
  return (
    <Group title="Usage">
      <ul className={ROWS}>
        <Row icon="dashboard" title="Recorded tokens">
          <span className="text-faint text-ink-3 tabular-nums">
            {`${input.toLocaleString("en-US")} in · ${cached.toLocaleString("en-US")} cached · ${output.toLocaleString("en-US")} out`}
            {data.model_billed_usd > 0 ? ` · $${data.model_billed_usd.toFixed(4)}` : ""}
          </span>
        </Row>
      </ul>
    </Group>
  );
}
