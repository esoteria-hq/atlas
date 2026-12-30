// Settings › Models › Language › Background tasks: optional dedicated model and reasoning effort
// for routines, wake-ups, hourly rounds, and Rolodex runs, on the active subscription, any API
// provider or local model server, or inheriting the primary model with custom effort.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type {
  BackgroundModelMode,
  ModelKeyProgramsView,
  ModelKeySaveBackgroundParams,
  ModelKeyView,
  ModelProviderName,
  ModelProviderView,
  ReasoningEffort,
  SubscriptionName,
} from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import {
  localServersQuery,
  MODEL_KEY,
  type ModelsAsked,
  modelListQuery,
} from "../../api/model-key";
import { useEngineComputer } from "../../api/self-hosted";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { attempt } from "../../lib/attempt";
import { useTimer } from "../../lib/timers";
import { useOffline } from "../../store/reach";
import { isModelServer, LEAST_KEY, typedAddress } from "./KeyForm";
import { type ChosenModel, choicesOf, ModelChoice } from "./ModelChoice";
import { choiceLabel, CUSTOM_VALUE, mergeModelChoices } from "./model-fields";
import { PLAN_PROGRAM } from "./PlanAccount";
import { Commands, FIELD, Group, NOTE, Row, ROWS, Segmented } from "./settings-parts";

const ALL_EFFORT_OPTIONS: readonly { value: ReasoningEffort; label: string }[] = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "xhigh", label: "XHigh" },
  { value: "max", label: "Max" },
  { value: "ultra", label: "Ultra" },
];

const DEFAULT_EFFORT_VALUES: readonly ReasoningEffort[] = ["low", "medium", "high", "max"];

const EFFORT_LABEL: Record<ReasoningEffort, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  xhigh: "XHigh",
  max: "Max",
  ultra: "Ultra",
};

const PREFERRED_SUBSCRIPTION_MODEL: Record<SubscriptionName, string> = {
  claude: "claude-sonnet-5-5",
  chatgpt: "gpt-5.6-luna",
};

const SUBSCRIPTION_HELPER: Record<SubscriptionName, string> = {
  claude: "Uses your active Claude subscription (Claude models only).",
  chatgpt: "Uses your active ChatGPT subscription (ChatGPT and Codex models only).",
};

function subscriptionModelsOf(
  name: SubscriptionName,
  shown: ModelKeyView,
  programs: ModelKeyProgramsView | undefined,
): readonly string[] {
  const fromProgram = programs?.[name].models;
  if (fromProgram && fromProgram.length > 0) return fromProgram;
  const fallbackProvider = name === "claude" ? "anthropic" : "openai";
  return shown.providers.find((each) => each.name === fallbackProvider)?.models ?? [];
}

function defaultSubscriptionModel(
  name: SubscriptionName,
  options: readonly string[],
  saved: string | null,
): string {
  if (saved) return saved;
  const preferred = PREFERRED_SUBSCRIPTION_MODEL[name];
  if (options.includes(preferred)) return preferred;
  return options[0] ?? "";
}

export function BackgroundModelSection({
  shown,
  programs,
}: {
  shown: ModelKeyView;
  programs: ModelKeyProgramsView | undefined;
}) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const queries = useQueryClient();
  const offline = useOffline();
  const bg = shown.background ?? { mode: "inherit" as const, effort: "medium" as const };
  const customized = bg.mode !== "inherit" || bg.saved_at != null;
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const bgProvider =
    bg.mode === "provider" ? shown.providers.find((each) => each.name === bg.provider) : undefined;

  const remove = async () => {
    setRemoving(true);
    const removed = await attempt(engine.once("model_key.remove_background", {}));
    if (removed.ok) {
      if (removed.value instanceof AlreadyDone)
        void queries.invalidateQueries({ queryKey: MODEL_KEY });
      else queries.setQueryData(MODEL_KEY, removed.value);
      toast("Background tasks now use your active model and default effort.");
      setEditing(false);
    } else toast(reason(removed.error));
    setRemoving(false);
  };

  const effortLabel = EFFORT_LABEL[bg.effort ?? "medium"];
  let title = "Same as active model";
  let subtitle = `Routines, wake-ups & memory upkeep · ${effortLabel} effort`;
  if (bg.mode === "subscription") {
    const plan = `${PLAN_PROGRAM[bg.subscription].plan} subscription`;
    title = `${plan} · ${bg.model}`;
    subtitle = `Routines, wake-ups & memory upkeep · ${effortLabel} effort`;
  } else if (bg.mode === "provider") {
    title = `${bgProvider?.shown ?? bg.provider} · ${bg.model}`;
    subtitle = bg.refused
      ? bg.refused
      : `Routines, wake-ups & memory upkeep · ${effortLabel} effort${bg.address ? ` · ${typedAddress(bg.address)}` : ""}`;
  }

  const serverNotes =
    bg.mode === "provider" && bg.provider === "model-server" ? (bg.notes ?? []) : [];

  return (
    <Group title="Background tasks" anchor="background-model">
      <ul className={ROWS}>
        <Row icon="moon" title={title} sub={subtitle}>
          <div className="flex items-center gap-2">
            {customized && (
              <Button
                size="sm"
                variant="quiet"
                disabled={removing || offline}
                onClick={() => void remove()}
              >
                Reset
              </Button>
            )}
            <Button
              size="sm"
              variant="quiet"
              disabled={removing || offline}
              onClick={() => setEditing((open) => !open)}
            >
              {editing ? "Close" : customized ? "Edit" : "Customize"}
            </Button>
          </div>
        </Row>
      </ul>
      {serverNotes.map((note) => (
        <p key={note} className={NOTE}>
          {note}
        </p>
      ))}
      {editing && (
        <BackgroundKeyForm
          key={shown.subscription?.name ?? "none"}
          shown={shown}
          programs={programs}
          computer={computer}
          onSaved={() => setEditing(false)}
        />
      )}
    </Group>
  );
}

function BackgroundKeyForm({
  shown,
  programs,
  computer,
  onSaved,
}: {
  shown: ModelKeyView;
  programs: ModelKeyProgramsView | undefined;
  computer: string;
  onSaved: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const bg = shown.background ?? { mode: "inherit" as const, effort: "medium" as const };
  const activeSub = shown.subscription;
  const sourceOptions: readonly { value: BackgroundModelMode; label: string }[] = activeSub
    ? [
        { value: "inherit", label: "Same as active" },
        { value: "subscription", label: "Same subscription" },
        { value: "provider", label: "API provider or local" },
      ]
    : [
        { value: "inherit", label: "Same as active" },
        { value: "provider", label: "API provider or local" },
      ];
  const initialMode: BackgroundModelMode =
    bg.mode === "subscription" && !activeSub ? "inherit" : bg.mode;
  const [mode, setMode] = useState<BackgroundModelMode>(initialMode);
  const effectiveMode: BackgroundModelMode =
    mode === "subscription" && !activeSub ? "inherit" : mode;

  const subModels = activeSub ? subscriptionModelsOf(activeSub.name, shown, programs) : [];
  const savedSubModel =
    bg.mode === "subscription" && activeSub && bg.subscription === activeSub.name ? bg.model : null;
  const subProgram = activeSub ? programs?.[activeSub.name] : undefined;
  const subChoices = mergeModelChoices(
    subProgram?.model_choices,
    subProgram?.models_listed ? [] : subModels,
    savedSubModel ?? undefined,
  );
  const subOptions = subChoices.map((choice) => choice.name);
  const [subSelected, setSubSelected] = useState(() =>
    activeSub ? defaultSubscriptionModel(activeSub.name, subOptions, savedSubModel) : "",
  );
  const [subCustomModel, setSubCustomModel] = useState("");

  const firstProvider =
    (bg.mode === "provider"
      ? shown.providers.find((each) => each.name === bg.provider)
      : undefined) ??
    (shown.provider ? shown.providers.find((each) => each.name === shown.provider) : undefined) ??
    shown.providers[0];
  const [providerName, setProviderName] = useState<ModelProviderName | undefined>(
    firstProvider?.name,
  );
  const chosen: ModelProviderView | undefined = shown.providers.find(
    (each) => each.name === providerName,
  );
  const [model, setModel] = useState<ChosenModel>({
    from: "choice",
    name:
      bg.mode === "provider" && bg.provider === firstProvider?.name && bg.model
        ? bg.model
        : (firstProvider?.models[0] ?? ""),
  });
  const [address, setAddress] = useState(
    bg.mode === "provider" && bg.provider === "model-server" && bg.address
      ? typedAddress(bg.address)
      : shown.provider === "model-server" && shown.address
        ? typedAddress(shown.address)
        : "",
  );
  const [key, setKey] = useState("");
  const [effort, setEffort] = useState<ReasoningEffort>(bg.effort ?? "medium");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [asked, setAsked] = useState<ModelsAsked>({ key: "", address, asked: 0 });
  const settle = useTimer();

  const ask = (next: { key: string; address: string }) =>
    setAsked((before) => ({
      key: next.key.trim().length >= LEAST_KEY ? next.key.trim() : "",
      address: next.address.trim(),
      asked: before.asked + 1,
    }));
  const askSoon = (next: { key: string; address: string }) => settle.start(600, () => ask(next));

  const server = chosen !== undefined && isModelServer(chosen);
  const localServers =
    useQuery({
      ...localServersQuery(engine),
      enabled: effectiveMode === "provider" && server && shown.plan === null,
    }).data?.servers ?? [];
  const list = useQuery({
    ...modelListQuery({ engine, provider: chosen?.name ?? "openai", asked, server }),
    enabled:
      effectiveMode === "provider" && chosen !== undefined && (!server || asked.address !== ""),
  });

  const reusesBackground =
    chosen !== undefined &&
    bg.mode === "provider" &&
    bg.provider === chosen.name &&
    (!server || address.trim() === typedAddress(bg.address ?? ""));
  const reusesPrimary =
    chosen !== undefined &&
    shown.provider === chosen.name &&
    (!server || address.trim() === typedAddress(shown.address ?? ""));
  const keepsKey = reusesBackground || reusesPrimary;

  const effectiveSubModel =
    subSelected === CUSTOM_VALUE ? subCustomModel.trim() : subSelected.trim();
  const activeSubModel =
    effectiveMode === "subscription"
      ? effectiveSubModel
      : effectiveMode === "inherit" && activeSub
        ? (activeSub.model ?? undefined)
        : undefined;
  const subChoice = activeSubModel
    ? subChoices.find((each) => each.name === activeSubModel)
    : undefined;
  const subSupported = subChoice?.efforts;
  const effortOptions = ALL_EFFORT_OPTIONS.filter((option) =>
    new Set<ReasoningEffort>([
      ...(subSupported && subSupported.length > 0 ? subSupported : DEFAULT_EFFORT_VALUES),
      effort,
    ]).has(option.value),
  );

  const pick = (picked: string) => {
    const next = shown.providers.find((each) => each.name === picked);
    if (!next) return;
    const nextAddress = isModelServer(next)
      ? bg.mode === "provider" && bg.provider === "model-server" && bg.address
        ? typedAddress(bg.address)
        : shown.provider === "model-server" && shown.address
          ? typedAddress(shown.address)
          : address
      : address;
    setProviderName(next.name);
    setAddress(nextAddress);
    setModel({
      from: "choice",
      name:
        bg.mode === "provider" && bg.provider === next.name && bg.model
          ? bg.model
          : (next.models[0] ?? ""),
    });
    setKey("");
    settle.cancel();
    ask({ key: "", address: nextAddress });
    setProblem(null);
  };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setProblem(null);

    let params: ModelKeySaveBackgroundParams;
    let message: string;
    if (effectiveMode === "inherit") {
      params = { mode: "inherit", effort };
      message = `Background tasks now run at ${EFFORT_LABEL[effort]} effort.`;
    } else if (effectiveMode === "subscription" && activeSub) {
      params = {
        mode: "subscription",
        subscription: activeSub.name,
        model: effectiveSubModel,
        effort,
      };
      message = `Background tasks now run on ${PLAN_PROGRAM[activeSub.name].plan} subscription · ${effectiveSubModel}.`;
    } else if (chosen) {
      params = {
        mode: "provider",
        provider: chosen.name,
        model: model.name.trim(),
        key: keepsKey && !key.trim() ? null : key,
        effort,
        ...(server ? { address: address.trim() } : {}),
      };
      message = `Background tasks now run on ${chosen.shown} · ${params.model}.`;
    } else {
      setBusy(false);
      return;
    }

    const saved = await attempt(engine.once("model_key.save_background", params));
    if (saved.ok) {
      if (saved.value instanceof AlreadyDone)
        void queries.invalidateQueries({ queryKey: MODEL_KEY });
      else queries.setQueryData(MODEL_KEY, saved.value);
      setKey("");
      toast(message);
      onSaved();
    } else setProblem(reason(saved.error));
    setBusy(false);
  };

  const submitDisabled =
    busy ||
    offline ||
    (effectiveMode === "subscription"
      ? !effectiveSubModel
      : effectiveMode === "provider"
        ? !chosen ||
          !model.name.trim() ||
          (server ? !address.trim() : !keepsKey && key.trim().length < LEAST_KEY)
        : false);

  return (
    <form
      aria-label="Background work model"
      autoComplete="off"
      className="mt-2"
      onSubmit={(event) => void save(event)}
    >
      <ul className={ROWS}>
        <Row title="Source">
          <Segmented
            label="Background source"
            value={effectiveMode}
            options={sourceOptions}
            size="sm"
            disabled={busy}
            onChange={(next) => {
              setMode(next);
              setProblem(null);
            }}
          />
        </Row>
        {effectiveMode === "subscription" && activeSub && (
          <Row title="Model" sub={SUBSCRIPTION_HELPER[activeSub.name]}>
            <span className="flex flex-col items-end gap-2">
              <Select
                className="w-[260px]"
                aria-label="Background model"
                value={subSelected}
                disabled={busy}
                onChange={(event) => {
                  setSubSelected(event.target.value);
                  setProblem(null);
                }}
              >
                {subChoices.map((each) => (
                  <option key={each.name} value={each.name}>
                    {choiceLabel(each)}
                  </option>
                ))}
                <option value={CUSTOM_VALUE}>Custom model ID…</option>
              </Select>
              {subSelected === CUSTOM_VALUE && (
                <input
                  aria-label="Custom background model ID"
                  className={`${FIELD} font-mono`}
                  type="text"
                  value={subCustomModel}
                  disabled={busy}
                  spellCheck={false}
                  placeholder={subModels[0] ?? "Enter model ID"}
                  onChange={(event) => {
                    setSubCustomModel(event.target.value);
                    setProblem(null);
                  }}
                />
              )}
            </span>
          </Row>
        )}
        {effectiveMode === "provider" && chosen && (
          <>
            <Row title="Provider">
              <Select
                className="w-[260px]"
                aria-label="Background provider"
                value={chosen.name}
                disabled={busy}
                onChange={(event) => pick(event.target.value)}
              >
                {shown.providers.map((each) => (
                  <option key={each.name} value={each.name}>
                    {isModelServer(each) ? "My own model" : each.shown}
                  </option>
                ))}
              </Select>
            </Row>
            {server && (
              <Row
                title="Address"
                sub={
                  <>
                    {`Where your model server answers on ${computer} or your network.`}
                    {localServers.length > 0 && (
                      <span className="mt-2 flex flex-wrap gap-1.5">
                        {localServers.map((found) => (
                          <Button
                            key={found.address}
                            type="button"
                            size="sm"
                            variant="quiet"
                            disabled={busy}
                            onClick={() => {
                              setAddress(found.address);
                              if (found.models[0]) {
                                setModel({ from: "choice", name: found.models[0] });
                              }
                              settle.cancel();
                              ask({ key, address: found.address });
                              setProblem(null);
                            }}
                          >
                            {found.models.length > 0
                              ? `Use ${found.name} · ${found.models.length}`
                              : `Use ${found.name}`}
                          </Button>
                        ))}
                      </span>
                    )}
                  </>
                }
              >
                <input
                  aria-label="Background address"
                  className={FIELD}
                  type="text"
                  value={address}
                  disabled={busy}
                  spellCheck={false}
                  placeholder="http://localhost:11434"
                  onChange={(event) => {
                    setAddress(event.target.value);
                    askSoon({ key, address: event.target.value });
                  }}
                />
              </Row>
            )}
            <Row title="Model">
              <ModelChoice
                choices={choicesOf(chosen, list.data)}
                chosen={model}
                disabled={busy}
                onChoose={setModel}
              />
            </Row>
            <Row title={server ? "Key" : `${chosen.shown} key`}>
              <input
                aria-label={server ? "Background key" : `Background ${chosen.shown} key`}
                className={FIELD}
                type="password"
                autoComplete="off"
                spellCheck={false}
                value={key}
                disabled={busy}
                placeholder={
                  reusesBackground
                    ? "Leave empty to keep saved key"
                    : reusesPrimary
                      ? "Uses your saved key (paste to override)"
                      : ""
                }
                onChange={(event) => {
                  setKey(event.target.value);
                  askSoon({ key: event.target.value, address });
                }}
              />
            </Row>
          </>
        )}
        <Row title="Reasoning effort">
          <Segmented
            label="Background reasoning effort"
            value={effort}
            options={effortOptions}
            size="sm"
            disabled={busy}
            onChange={setEffort}
          />
        </Row>
      </ul>
      <div className="mt-2 flex flex-wrap items-center justify-end gap-3 px-1">
        {problem && (
          <p role="alert" className="m-0 mr-auto text-meta text-ink-2">
            <Commands words={problem} />
          </p>
        )}
        <Button type="submit" size="sm" variant="primary" disabled={submitDisabled}>
          {busy ? "Checking…" : "Save background settings"}
        </Button>
      </div>
    </form>
  );
}
