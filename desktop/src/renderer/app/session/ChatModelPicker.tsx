// Per-chat model and reasoning effort picker mounted in the direct-chat Composer and Home AskBox.
import { useQueries, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type {
  Effort,
  ModelChoiceView,
  ModelKeyProgramsView,
  ModelKeyView,
  ModelProviderName,
  SubscriptionName,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import {
  modelKeyQuery,
  modelListQuery,
  programsQuery,
  type ModelsAsked,
} from "../../api/model-key";
import {
  PLAN_NAME,
  planAnswering,
  planOfModel,
  tightest,
  usedWords,
  usePlanUsage,
} from "../../api/plan-usage";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import { FIELD_LOOK } from "../../components/ui/field";
import { Popover, PopoverContent, PopoverTrigger } from "../../components/ui/popover";

interface EffortOption {
  readonly value: Effort;
  readonly label: string;
  readonly short: string;
}

const ALL_EFFORT_OPTIONS: readonly EffortOption[] = [
  { value: "none", label: "Off", short: "Off" },
  { value: "low", label: "Low", short: "Low" },
  { value: "medium", label: "Medium", short: "Med" },
  { value: "high", label: "High", short: "High" },
  { value: "xhigh", label: "XHigh", short: "XHigh" },
  { value: "max", label: "Max", short: "Max" },
  { value: "ultra", label: "Ultra", short: "Ultra" },
];

const DEFAULT_EFFORT_OPTIONS: readonly EffortOption[] = ALL_EFFORT_OPTIONS.filter(
  (option) =>
    option.value === "none" ||
    option.value === "low" ||
    option.value === "medium" ||
    option.value === "high" ||
    option.value === "max",
);

const SEARCH_THRESHOLD = 6;

interface ProviderSource {
  readonly id: string;
  readonly label: string;
  readonly provider: ModelProviderName;
  readonly server: boolean;
  readonly address: string;
  readonly fallbackModels: readonly string[];
  readonly subscription?: SubscriptionName;
}

interface ModelGroup {
  readonly id: string;
  readonly label: string;
  readonly subscription?: SubscriptionName | undefined;
  readonly choices: readonly ModelChoiceView[];
}

export function ChatModelPicker({
  modelOverride,
  effortOverride,
  disabled = false,
  placement = "above",
  align = "end",
  onChange,
}: {
  modelOverride: string | null;
  effortOverride: Effort | null;
  disabled?: boolean;
  placement?: "above" | "below";
  align?: "start" | "end";
  onChange: (modelOverride: string | null, effortOverride: Effort | null) => void;
}) {
  const engine = useEngine();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");

  const keyQuery = useQuery(modelKeyQuery(engine));
  const sources = providerSourcesOf(keyQuery.data);
  const defaultModel = defaultModelOf(keyQuery.data);
  const needsModels = open || modelOverride !== null;
  const hasSubscription = sources.some((source) => source.subscription !== undefined);

  const programs = useQuery({
    ...programsQuery(engine),
    enabled: needsModels && hasSubscription,
  });

  const listQueries = useQueries({
    queries: sources.map((source) => {
      const asked: ModelsAsked = { key: "", address: source.address, asked: 0 };
      return {
        ...modelListQuery({
          engine,
          provider: source.provider,
          asked,
          server: source.server,
        }),
        enabled: needsModels && (!source.server || source.address !== ""),
      };
    }),
  });

  const plans = usePlanUsage([], hasSubscription)?.plans ?? [];
  const usedOf = (name: SubscriptionName | undefined): string | null => {
    const nearest = tightest(plans.find((plan) => plan.name === name));
    return nearest ? usedWords(nearest) : null;
  };

  const close = () => {
    setOpen(false);
    setSearch("");
  };

  const groups = buildGroups(sources, listQueries, programs.data, modelOverride);
  const allChoices = groups.flatMap((group) => group.choices);
  const showSearch = allChoices.length > SEARCH_THRESHOLD;
  const needle = search.trim().toLowerCase();
  const filteredGroups = groups
    .map((group) => ({
      ...group,
      choices: needle
        ? group.choices.filter(
            (choice) =>
              choice.name.toLowerCase().includes(needle) ||
              (choice.shown?.toLowerCase().includes(needle) ?? false) ||
              formatModelName(choice.name).toLowerCase().includes(needle),
          )
        : group.choices,
    }))
    .filter((group) => group.choices.length > 0);
  const showGroupHeaders = groups.length > 1 || hasSubscription;
  const filteredCount = filteredGroups.reduce((sum, group) => sum + group.choices.length, 0);

  const activeTarget = modelOverride ?? defaultModel;
  const activeChoice = activeTarget
    ? allChoices.find((choice) => choice.name === activeTarget)
    : undefined;
  // At its plan's limit another plan answers, on a model of its own: the pill says which.
  const chosenPlan = modelOverride ? planOfModel(modelOverride) : (plans[0]?.name ?? null);
  const answering = chosenPlan
    ? planAnswering(plans, chosenPlan, keyQuery.data?.waterfall?.at_limit)
    : null;
  const pillModelLabel =
    answering && answering !== chosenPlan && plans.some((plan) => plan.name === chosenPlan)
      ? `${PLAN_NAME[answering]} for now`
      : activeTarget
        ? activeChoice?.shown?.trim() || formatModelName(activeTarget)
        : "Default";
  const effortBadge = effortOverride ? effortShortLabel(effortOverride) : null;
  const effortOptions = supportedEffortsOf(activeChoice);

  const pickModel = (choice: ModelChoiceView) => {
    const nextEffort =
      effortOverride !== null &&
      choice.efforts != null &&
      !choice.efforts.some((supported) => supported === effortOverride)
        ? null
        : effortOverride;
    onChange(choice.name, nextEffort);
    close();
  };

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        if (next) setOpen(true);
        else close();
      }}
    >
      <PopoverTrigger asChild>
        <button
          type="button"
          data-raw="chip"
          data-model-picker=""
          disabled={disabled}
          aria-label="Choose model"
          className={cn(
            "inline-flex h-8 max-w-[210px] flex-none items-center gap-1 rounded-full border border-hair-2 bg-paper px-2.5 text-faint font-medium text-ink-2 transition-colors hover:bg-paper-3 hover:text-ink disabled:pointer-events-none disabled:opacity-50",
            open && "bg-paper-3 text-ink",
          )}
        >
          <span className="min-w-0 truncate">{pillModelLabel}</span>
          {effortBadge && (
            <>
              <span aria-hidden="true" className="flex-none text-ink-4">
                ·
              </span>
              <span data-effort-badge="" className="flex-none text-ink-3">
                {effortBadge}
              </span>
            </>
          )}
          <Icon name={open ? "chevu" : "down"} size="xs" className="flex-none text-ink-3" />
        </button>
      </PopoverTrigger>
      <PopoverContent
        aria-label="Model and reasoning effort"
        side={placement === "below" ? "bottom" : "top"}
        align={align}
        sideOffset={8}
        className="flex max-h-(--radix-popover-content-available-height) w-[280px] flex-col overflow-hidden border border-hair-2"
      >
        {showSearch && (
          <div className="border-b border-hair-2 p-2">
            <input
              type="search"
              aria-label="Search models"
              placeholder="Search models…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              className={`${FIELD_LOOK} w-full px-2.5 py-1.5 text-meta`}
            />
          </div>
        )}

        <div
          role="listbox"
          aria-label="Available models"
          className="flex max-h-[240px] min-h-0 flex-col gap-0.5 overflow-y-auto p-1.5"
        >
          {!needle && (
            <button
              type="button"
              data-raw="row"
              role="option"
              aria-selected={modelOverride === null}
              onClick={() => {
                onChange(null, effortOverride);
                close();
              }}
              className={cn(
                "flex w-full items-center justify-between gap-2 rounded-[6px] px-2.5 py-1.5 text-left text-meta text-ink transition-colors hover:bg-paper-3",
                modelOverride === null && "bg-paper font-medium",
              )}
            >
              <span className="flex min-w-0 flex-col">
                <span className="truncate">Default</span>
                {defaultModel && (
                  <span className="truncate text-faint font-normal text-ink-3">
                    {formatModelName(defaultModel)}
                  </span>
                )}
              </span>
              {modelOverride === null && (
                <Icon name="check" size="xs" className="flex-none text-ink" />
              )}
            </button>
          )}

          {filteredGroups.map((group) => (
            <div key={group.id} className="flex flex-col gap-0.5">
              {showGroupHeaders && (
                <div
                  data-model-group={group.id}
                  className="flex items-baseline justify-between gap-2 px-2.5 pt-2 pb-0.5 text-[0.6875rem] font-medium tracking-[0.02em] text-ink-3"
                >
                  <span>{group.label}</span>
                  {usedOf(group.subscription)}
                </div>
              )}
              {group.choices.map((choice) => {
                const selected = modelOverride === choice.name;
                const label = choice.shown?.trim() || formatModelName(choice.name);
                const sublabel =
                  label.toLowerCase() !== choice.name.toLowerCase() ? choice.name : null;
                return (
                  <button
                    key={`${group.id}:${choice.name}`}
                    type="button"
                    data-raw="row"
                    role="option"
                    aria-selected={selected}
                    onClick={() => pickModel(choice)}
                    className={cn(
                      "flex w-full items-center justify-between gap-2 rounded-[6px] px-2.5 py-1.5 text-left text-meta text-ink transition-colors hover:bg-paper-3",
                      selected && "bg-paper font-medium",
                    )}
                  >
                    <span className="flex min-w-0 flex-col">
                      <span className="truncate">{label}</span>
                      {sublabel && (
                        <span className="truncate text-faint font-normal text-ink-3">
                          {sublabel}
                        </span>
                      )}
                    </span>
                    {selected && <Icon name="check" size="xs" className="flex-none text-ink" />}
                  </button>
                );
              })}
            </div>
          ))}

          {filteredCount === 0 && needle && (
            <p className="m-0 px-2.5 py-2 text-faint text-ink-3">No matching models</p>
          )}
        </div>

        {effortOptions.length > 0 && (
          <div className="flex flex-col gap-1.5 border-t border-hair-2 bg-paper p-2">
            <span className="text-[0.6875rem] font-medium tracking-[0.02em] text-ink-3">
              Effort
            </span>
            <div role="group" aria-label="Reasoning effort" className="flex gap-1">
              {effortOptions.map((option) => {
                const selected = effortOverride === option.value;
                return (
                  <button
                    key={option.value}
                    type="button"
                    data-raw="chip"
                    aria-pressed={selected}
                    onClick={() => onChange(modelOverride, selected ? null : option.value)}
                    className={cn(
                      "flex h-7 flex-1 items-center justify-center rounded-[6px] px-1.5 text-faint font-medium transition-colors",
                      selected
                        ? "bg-ink text-paper-2"
                        : "bg-paper-2 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:bg-paper-3 hover:text-ink",
                    )}
                  >
                    {option.label}
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
}

function defaultModelOf(view: ModelKeyView | undefined): string | null {
  if (!view) return null;
  if (view.use === "claude-subscription" || view.use === "chatgpt-subscription") {
    return view.subscription?.model ?? view.model;
  }
  if (view.subscription?.model) return view.subscription.model;
  return view.model;
}

function providerSourcesOf(view: ModelKeyView | undefined): ProviderSource[] {
  if (!view) return [];
  const sources: ProviderSource[] = [];
  const seenProviders = new Set<ModelProviderName>();
  const findProvider = (name: ModelProviderName) =>
    view.providers.find((item) => item.name === name);

  const addSubscription = (
    name: SubscriptionName,
    model: string | null | undefined,
    backup: boolean,
  ) => {
    const provider: ModelProviderName = name === "claude" ? "anthropic" : "openai";
    const info = findProvider(provider);
    const baseLabel = name === "claude" ? "Claude" : "ChatGPT";
    sources.push({
      id: `sub:${name}`,
      label: backup ? `${baseLabel} (backup)` : baseLabel,
      provider,
      server: false,
      address: "",
      fallbackModels: prependUnique(info?.models ?? [], model),
      subscription: name,
    });
    seenProviders.add(provider);
  };

  const primarySub: SubscriptionName | null =
    view.subscription?.name ??
    (view.use === "claude-subscription"
      ? "claude"
      : view.use === "chatgpt-subscription"
        ? "chatgpt"
        : null);
  if (primarySub) {
    addSubscription(primarySub, view.subscription?.model ?? view.model, false);
  }

  const backupSub = view.waterfall?.backup ?? null;
  if (backupSub && backupSub.name !== primarySub) {
    addSubscription(backupSub.name, backupSub.model, true);
  }

  const hasSavedApiKey =
    view.provider !== null && ((view.saved_at !== null && !view.refused) || view.use === "own-key");
  if (hasSavedApiKey && view.provider) {
    if (!seenProviders.has(view.provider)) {
      const info = findProvider(view.provider);
      sources.push({
        id: `api:${view.provider}`,
        label: info?.shown ?? view.provider,
        provider: view.provider,
        server: view.provider === "model-server",
        address: (view.address ?? "").replace(/\/v1$/, ""),
        fallbackModels: prependUnique(info?.models ?? [], view.model),
      });
      seenProviders.add(view.provider);
    } else if (view.model) {
      const idx = sources.findIndex((item) => item.provider === view.provider);
      const existing = idx >= 0 ? sources[idx] : undefined;
      if (existing) {
        sources[idx] = {
          ...existing,
          fallbackModels: prependUnique(existing.fallbackModels, view.model),
        };
      }
    }
  }

  if (sources.length === 0) {
    const recipient = view.recipients.find((item) => item.runs_atlas)?.name;
    const matched = view.providers.find((item) => item.name === recipient) ?? view.providers[0];
    if (matched) {
      sources.push({
        id: `default:${matched.name}`,
        label: matched.shown,
        provider: matched.name,
        server: matched.name === "model-server",
        address: (view.address ?? "").replace(/\/v1$/, ""),
        fallbackModels: prependUnique(matched.models, view.model),
      });
    }
  }
  return sources;
}

function buildGroups(
  sources: readonly ProviderSource[],
  listQueries: readonly { data?: { models: ModelChoiceView[]; listed: boolean } | undefined }[],
  programs: ModelKeyProgramsView | undefined,
  selected: string | null,
): ModelGroup[] {
  const seenNames = new Set<string>();
  const groups: ModelGroup[] = [];

  for (const [index, source] of sources.entries()) {
    const listData = listQueries[index]?.data;
    const program = source.subscription ? programs?.[source.subscription] : undefined;
    const live = program?.models_listed
      ? program.model_choices
      : listData?.listed
        ? listData.models
        : program?.model_choices?.length
          ? program.model_choices
          : listData?.models;
    const fallbacks = listData?.listed || program?.models_listed ? [] : source.fallbackModels;
    const choices: ModelChoiceView[] = [];
    for (const choice of live ?? []) {
      if (!choice.name || seenNames.has(choice.name)) continue;
      seenNames.add(choice.name);
      choices.push(choice);
    }
    for (const [fIdx, name] of fallbacks.entries()) {
      if (!name || seenNames.has(name)) continue;
      seenNames.add(name);
      choices.push({
        name,
        shown: null,
        recommended: (live?.length ?? 0) === 0 && fIdx === 0,
        efforts: null,
      });
    }
    if (choices.length > 0) {
      groups.push({
        id: source.id,
        label: source.label,
        subscription: source.subscription,
        choices,
      });
    }
  }

  if (selected && !seenNames.has(selected)) {
    const custom: ModelChoiceView = {
      name: selected,
      shown: null,
      recommended: false,
      efforts: null,
    };
    if (groups.length > 0 && groups[0]) {
      groups[0] = { ...groups[0], choices: [custom, ...groups[0].choices] };
    } else {
      groups.push({ id: "selected", label: "Model", choices: [custom] });
    }
  }
  return groups;
}

function supportedEffortsOf(choice: ModelChoiceView | undefined): readonly EffortOption[] {
  const supported = choice?.efforts;
  if (supported == null) return DEFAULT_EFFORT_OPTIONS;
  return ALL_EFFORT_OPTIONS.filter((option) =>
    supported.some((allowed) => allowed === option.value),
  );
}

function prependUnique(
  models: readonly string[],
  first: string | null | undefined,
): readonly string[] {
  if (!first) return models;
  return [first, ...models.filter((item) => item !== first)];
}

function shortModelName(model: string): string {
  const slash = model.lastIndexOf("/");
  return slash >= 0 ? model.slice(slash + 1) : model;
}

function formatModelName(model: string): string {
  const short = shortModelName(model);
  const claude = /^claude-(opus|sonnet|haiku)-(\d+)-(\d+)(?:-(\d+))?$/i.exec(short);
  if (claude) {
    const family = claude[1]
      ? claude[1].charAt(0).toUpperCase() + claude[1].slice(1).toLowerCase()
      : "";
    return `Claude ${family} ${claude[2]}.${claude[3]}`;
  }
  const gpt = /^gpt-([\d.]+)(?:-(.+))?$/i.exec(short);
  if (gpt) {
    const tail = gpt[2]
      ? ` ${gpt[2]
          .split("-")
          .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
          .join(" ")}`
      : "";
    return `GPT-${gpt[1]}${tail}`;
  }
  const gemini = /^gemini-([\d.]+)-(.+)$/i.exec(short);
  if (gemini) {
    const tail = gemini[2]
      ? ` ${gemini[2]
          .split("-")
          .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
          .join(" ")}`
      : "";
    return `Gemini ${gemini[1]}${tail}`;
  }
  return short;
}

function effortShortLabel(effort: Effort): string {
  const found = ALL_EFFORT_OPTIONS.find((option) => option.value === effort);
  if (found) return found.short;
  return effort.charAt(0).toUpperCase() + effort.slice(1);
}
