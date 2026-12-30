// Settings › Models › Decision: None (direct to Language), same as Language, or any dedicated
// provider (OpenAI, Anthropic, Perplexity, OpenRouter, Gemini, DeepSeek, TypeSafe Jev, Local).
import { type FormEvent, useState } from "react";
import type {
  DecisionProviderChoice,
  DecisionProviderView,
  DecisionView,
} from "../../../contract/generated";
import { useDecision, useDecisionActions } from "../../api/decision";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { CUSTOM_VALUE, MODEL_INPUT } from "./model-fields";
import { BOX, Group, NotReady, notSaved, StatusDot } from "./settings-parts";

function activeDescription(view: DecisionView): string {
  if (view.mode === "none") {
    return "No separate decision filter runs before waking Atlas. Pick a provider below to filter noisy events cheaply.";
  }
  if (view.mode === "same_as_language") {
    return "Runs a quick yes/no filter with your Language model before waking a full run.";
  }
  return "Dedicated decision model filters incoming app events cheaply. Falls back to your Language model if unavailable.";
}

export function DecisionPane() {
  const read = useDecision();
  const actions = useDecisionActions();
  const offline = useOffline();
  const [busy, setBusy] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const view = read.data;
  if (!view) return <NotReady failed={read.isError} onRetry={() => void read.refetch()} />;

  const chooseMode = async (provider: DecisionProviderChoice, message: string) => {
    setBusy(provider);
    const res = await attempt(actions.choose({ provider }));
    setBusy(null);
    if (!res.ok) {
      toast(notSaved(res.error, { refusals: true }));
      return;
    }
    toast(message);
  };

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-sheet bg-paper px-4 py-3 shadow-[inset_0_0_0_1px_var(--color-hair)]">
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="text-faint font-medium text-ink-3">Active decision model</span>
          <span className="truncate text-body font-medium text-ink">{view.active_label}</span>
          <span className="text-faint text-ink-3">{activeDescription(view)}</span>
        </div>
        <div className="flex items-center gap-2.5">
          <StatusDot tone={view.mode === "none" ? "muted" : "ok"}>
            {view.mode === "none" ? "Direct" : "Active"}
          </StatusDot>
          {view.mode !== "none" && (
            <Button
              size="sm"
              variant="quiet"
              disabled={offline || busy !== null}
              onClick={() => void chooseMode("off", "Decision filter set to None.")}
            >
              Set to None
            </Button>
          )}
        </div>
      </div>

      <Group title="Default behavior" anchor="decision-default">
        <ul
          role="radiogroup"
          aria-label="Decision default behavior"
          className={`${BOX} m-0 list-none p-0`}
        >
          <li>
            <button
              type="button"
              role="radio"
              aria-checked={view.mode === "none"}
              disabled={offline || busy !== null}
              onClick={() =>
                view.mode !== "none" && void chooseMode("off", "Decision filter set to None.")
              }
              className="flex min-h-[52px] w-full items-center gap-4 px-4 py-3 text-left transition-colors hover:bg-paper disabled:opacity-60"
            >
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="flex items-center gap-2 text-body font-medium text-ink">
                  None (direct to language model)
                  <Chip>Default</Chip>
                </span>
                <span className="text-faint text-ink-3">
                  No separate decision model. Incoming triggers go straight to your Language model.
                </span>
              </span>
              {view.mode === "none" && <Icon name="check" size="s" />}
            </button>
          </li>
          <li>
            <button
              type="button"
              role="radio"
              aria-checked={view.mode === "same_as_language"}
              disabled={offline || busy !== null}
              onClick={() =>
                view.mode !== "same_as_language" &&
                void chooseMode("llm", "Using your Language model to filter events.")
              }
              className="flex min-h-[52px] w-full items-center gap-4 px-4 py-3 text-left transition-colors hover:bg-paper disabled:opacity-60"
            >
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="text-body font-medium text-ink">
                  Filter with my language model
                </span>
                <span className="text-faint text-ink-3">
                  Runs a quick yes/no noise filter using your configured Language model. No extra
                  key needed.
                </span>
              </span>
              {view.mode === "same_as_language" && <Icon name="check" size="s" />}
            </button>
          </li>
        </ul>
      </Group>

      <Group title="Dedicated decision providers" anchor="decision-providers">
        <div className={BOX}>
          {view.providers.map((provider) => (
            <DecisionProviderRow
              key={provider.id}
              provider={provider}
              active={view.mode === "provider" && view.active_provider === provider.id}
              open={openId === provider.id}
              disabled={offline || busy !== null}
              onToggle={() => setOpenId((prev) => (prev === provider.id ? null : provider.id))}
              onSaved={() => setOpenId(null)}
            />
          ))}
        </div>
      </Group>
    </>
  );
}

function DecisionProviderRow({
  provider,
  active,
  open,
  disabled,
  onToggle,
  onSaved,
}: {
  provider: DecisionProviderView;
  active: boolean;
  open: boolean;
  disabled: boolean;
  onToggle: () => void;
  onSaved: () => void;
}) {
  return (
    <div data-ui-anchor={`decision-${provider.id}`}>
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-paper"
      >
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="flex flex-wrap items-center gap-2 text-body font-medium text-ink">
            {provider.name}
            {active && <Chip tone="ok">Active</Chip>}
            <Chip>{provider.badge}</Chip>
            {provider.reuses_language_key && !provider.is_local && <Chip>Key saved</Chip>}
          </span>
          <span className="truncate text-faint text-ink-3">
            {provider.connected
              ? provider.selected_model
              : provider.is_local
                ? "Select model & server URL"
                : "Select model & API key"}
          </span>
        </span>
        <span className="flex flex-none items-center gap-2.5">
          <StatusDot tone={provider.connected ? "ok" : "muted"}>
            {provider.connected ? "Connected" : "Configure"}
          </StatusDot>
          <Icon name={open ? "down" : "chev"} size="s" className="text-ink-3" />
        </span>
      </button>
      {open && (
        <DecisionProviderForm
          key={`${provider.id}:${provider.selected_model}:${provider.base_url ?? ""}`}
          provider={provider}
          active={active}
          disabled={disabled}
          onSaved={onSaved}
        />
      )}
    </div>
  );
}

function DecisionProviderForm({
  provider,
  active,
  disabled,
  onSaved,
}: {
  provider: DecisionProviderView;
  active: boolean;
  disabled: boolean;
  onSaved: () => void;
}) {
  const actions = useDecisionActions();
  const [selected, setSelected] = useState(provider.selected_model);
  const [customModel, setCustomModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState(provider.base_url ?? "");
  const [saving, setSaving] = useState(false);

  const isCustom = selected === CUSTOM_VALUE;
  const effectiveModel = isCustom ? customModel.trim() : selected;
  const locked = disabled || saving;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!effectiveModel) {
      toast("Enter a model ID first.");
      return;
    }
    setSaving(true);
    const res = await attempt(
      actions.choose({
        provider: provider.id,
        model: effectiveModel,
        ...(provider.is_local ? { base_url: baseUrl.trim() || null } : {}),
        ...(!provider.is_local && apiKey.trim() ? { key: apiKey.trim() } : {}),
      }),
    );
    setSaving(false);
    if (!res.ok) {
      toast(notSaved(res.error, { refusals: true }));
      return;
    }
    setApiKey("");
    toast(`Using ${provider.name} (${effectiveModel}) for decisions.`);
    onSaved();
  }

  async function stopUsing() {
    setSaving(true);
    const res = await attempt(actions.choose({ provider: "off" }));
    setSaving(false);
    if (!res.ok) {
      toast(notSaved(res.error, { refusals: true }));
      return;
    }
    toast("Decision filter set to None.");
    onSaved();
  }

  async function removeKey() {
    setSaving(true);
    const res = await attempt(actions.removeKey({ provider: provider.id }));
    setSaving(false);
    if (!res.ok) {
      toast(notSaved(res.error, { refusals: true }));
      return;
    }
    toast(`${provider.name} key removed.`);
  }

  return (
    <form
      onSubmit={(event) => void submit(event)}
      className="flex flex-col gap-3 border-t border-hair-2 bg-paper px-4 py-3.5"
    >
      <div className="grid grid-cols-2 gap-3 max-[560px]:grid-cols-1">
        <label className="flex flex-col gap-1 text-faint font-medium text-ink-2">
          <span>Model</span>
          <Select
            className="w-full"
            size="sm"
            aria-label={`${provider.name} decision model`}
            value={selected}
            disabled={locked}
            onChange={(event) => setSelected(event.target.value)}
          >
            {provider.models.map((modelId) => (
              <option key={modelId} value={modelId}>
                {modelId}
              </option>
            ))}
            <option value={CUSTOM_VALUE}>Custom model ID…</option>
          </Select>
        </label>

        {provider.is_local ? (
          <label className="flex flex-col gap-1 text-faint font-medium text-ink-2">
            <span>Server base URL</span>
            <input
              type="text"
              aria-label={`${provider.name} base URL`}
              value={baseUrl}
              disabled={locked}
              placeholder="http://127.0.0.1:11434/v1"
              onChange={(event) => setBaseUrl(event.target.value)}
              className={MODEL_INPUT}
            />
          </label>
        ) : (
          <label className="flex flex-col gap-1 text-faint font-medium text-ink-2">
            <span>{provider.connected ? "API key (optional override)" : "API key"}</span>
            <input
              type="password"
              aria-label={`${provider.name} API key`}
              value={apiKey}
              disabled={locked}
              placeholder={
                provider.reuses_language_key
                  ? "Reusing Language key (paste to override)"
                  : provider.key_from
                    ? "Key saved (paste to replace)"
                    : `Paste ${provider.name} API key`
              }
              onChange={(event) => setApiKey(event.target.value)}
              className={MODEL_INPUT}
            />
          </label>
        )}
      </div>

      {isCustom && (
        <label className="flex flex-col gap-1 text-faint font-medium text-ink-2">
          <span>Custom model ID</span>
          <input
            type="text"
            aria-label={`${provider.name} custom model ID`}
            value={customModel}
            disabled={locked}
            placeholder={`Enter any ${provider.name} model ID`}
            onChange={(event) => setCustomModel(event.target.value)}
            className={MODEL_INPUT}
          />
        </label>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-faint text-ink-3">
          {provider.is_local
            ? "Any local model server on this computer or network"
            : `Select a preset or any custom ${provider.name} model ID`}
        </span>
        <div className="flex flex-wrap items-center gap-2">
          {provider.key_from === "key_file" && (
            <Button
              type="button"
              size="sm"
              variant="quiet"
              disabled={locked}
              onClick={() => void removeKey()}
            >
              Remove key
            </Button>
          )}
          {active && (
            <Button
              type="button"
              size="sm"
              variant="quiet"
              disabled={locked}
              onClick={() => void stopUsing()}
            >
              Stop using
            </Button>
          )}
          <Button type="submit" size="sm" variant="primary" disabled={locked}>
            Use for decisions
          </Button>
        </div>
      </div>
    </form>
  );
}
