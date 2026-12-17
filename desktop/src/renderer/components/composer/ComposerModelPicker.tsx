// The composer's model and reasoning effort: the model the next reply runs on, from those the
// user's subscription or key serves, and how hard it thinks; Settings › Models holds the rest.
import { useQuery } from "@tanstack/react-query";
import { Popover } from "radix-ui";
import { useState } from "react";
import type {
  ModelKeyProgramsView,
  ModelKeyView,
  ModelListView,
  ReasoningEffort,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { modelKeyQuery, modelListQuery, programsQuery } from "../../api/model-key";
import { useModelEffortActions } from "../../api/model-usage";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import { Icon } from "../icon";
import { toast } from "../toast";
import { Button } from "../ui/button";

const EFFORTS: readonly { value: ReasoningEffort; label: string }[] = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "max", label: "Max" },
];

const EFFORT_WORDS: Record<ReasoningEffort, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  xhigh: "XHigh",
  max: "Max",
  ultra: "Ultra",
};

type ModelOption = { name: string; shown: string };

export function ComposerModelPicker({ disabled = false }: { disabled?: boolean | undefined }) {
  const engine = useEngine();
  const navigator = useNavigator();
  const { setEffort, switchModel } = useModelEffortActions();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState("");
  const view = useQuery(modelKeyQuery(engine)).data;
  const onSubscription =
    view?.use === "claude-subscription" || view?.use === "chatgpt-subscription";
  const onOwnKey = view?.use === "own-key" && Boolean(view.provider);
  const programs = useQuery({ ...programsQuery(engine), enabled: onSubscription }).data;
  const liveModels = useQuery({
    ...modelListQuery({
      engine,
      provider: view?.provider ?? "openai",
      asked: { key: "", address: view?.address ?? "", asked: 0 },
      server: view?.provider === "model-server",
    }),
    enabled: open && onOwnKey && (view?.provider !== "model-server" || Boolean(view?.address)),
  });
  if (!view) return null;
  const options = modelOptions(view, programs, liveModels.data);
  const query = filter.trim().toLowerCase();
  const shownOptions = query
    ? options.filter(
        (option) =>
          option.shown.toLowerCase().includes(query) || option.name.toLowerCase().includes(query),
      )
    : options;
  const current = currentModel(view, options);
  const label = modelLabel(view, options, current);
  const effortWords = EFFORT_WORDS[view.effort];

  const run = async (change: Promise<void>) => {
    setBusy(true);
    const done = await attempt(change);
    setBusy(false);
    if (!done.ok)
      toast(done.error instanceof Error && done.error.message ? done.error.message : "Not saved.");
  };

  return (
    <Popover.Root
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) setFilter("");
      }}
    >
      <Popover.Trigger asChild disabled={disabled}>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-label="Model and reasoning effort"
          title="Model and reasoning effort"
        >
          <span className="max-w-[160px] truncate">{label}</span>
          <span className="text-ink-3">{effortWords}</span>
          <Icon name="down" size="xs" className="text-ink-3" />
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="end"
          sideOffset={6}
          className="z-61 flex w-[272px] flex-col gap-1 rounded-inset bg-paper p-1.5 shadow-pop"
        >
          <div className="flex items-center justify-between px-2 pt-1">
            <p className="m-0 text-faint font-medium text-ink-3">Model</p>
            {liveModels.isFetching && <span className="text-faint text-ink-3">Loading…</span>}
          </div>
          {options.length > 6 && (
            <input
              type="text"
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
              aria-label="Filter models"
              placeholder="Filter models…"
              className="mx-1 mb-0.5 h-7 rounded-[6px] border border-hair-2 bg-paper-2 px-2 text-faint text-ink placeholder:text-ink-3 outline-none focus:border-hair"
            />
          )}
          {options.length > 0 ? (
            <div
              role="radiogroup"
              aria-label="Model"
              className="flex max-h-56 flex-col overflow-y-auto"
            >
              {shownOptions.length > 0 ? (
                shownOptions.map((option) => {
                  const chosen = option.name === current;
                  return (
                    <button
                      key={option.name}
                      type="button"
                      role="radio"
                      aria-checked={chosen}
                      disabled={busy}
                      onClick={() => {
                        if (!chosen) void run(switchModel(option.name));
                      }}
                      className="flex h-8 shrink-0 items-center gap-2 rounded-[6px] px-2 text-left text-meta text-ink outline-none hover:bg-paper-3 focus-visible:bg-paper-3 disabled:text-ink-3"
                    >
                      <span className="min-w-0 flex-1 truncate">{option.shown}</span>
                      {chosen && <Icon name="check" size="s" />}
                    </button>
                  );
                })
              ) : (
                <p className="m-0 px-2 py-1.5 text-meta text-ink-3">No matching models.</p>
              )}
            </div>
          ) : (
            <p className="m-0 px-2 py-1.5 text-meta text-ink-2">
              {view.use === "atlas-key"
                ? "Atlas AI picks the model for each reply."
                : "Choose a model in Settings › Models."}
            </p>
          )}
          <div className="mx-1 my-1 h-px bg-hair-2" />
          <p className="m-0 px-2 text-faint font-medium text-ink-3">Reasoning effort</p>
          <div
            role="radiogroup"
            aria-label="Reasoning effort"
            className="mx-1 mb-1 grid grid-cols-4 gap-0.5 rounded-[6px] bg-paper-2 p-0.5"
          >
            {EFFORTS.map((effort) => {
              const chosen = effort.value === view.effort;
              return (
                <button
                  key={effort.value}
                  type="button"
                  role="radio"
                  aria-checked={chosen}
                  disabled={busy}
                  onClick={() => {
                    if (!chosen) void run(setEffort(effort.value));
                  }}
                  className="h-7 rounded-[6px] text-faint text-ink-2 outline-none hover:text-ink focus-visible:text-ink aria-checked:bg-paper aria-checked:font-medium aria-checked:text-ink border border-transparent aria-checked:border-hair-2 disabled:text-ink-3"
                >
                  {effort.label}
                </button>
              );
            })}
          </div>
          <div className="mx-1 my-1 h-px bg-hair-2" />
          <button
            type="button"
            className="h-7 px-2 text-left text-faint text-ink-2 outline-none hover:text-ink focus-visible:text-ink focus-visible:underline"
            onClick={() => {
              setOpen(false);
              navigator.go("settings", { tab: "model" });
            }}
          >
            Model settings →
          </button>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

function currentModel(view: ModelKeyView, options: ModelOption[]): string | null {
  if (view.use === "claude-subscription" || view.use === "chatgpt-subscription")
    return view.subscription?.model ?? options[0]?.name ?? null;
  return view.model;
}

/** The models the active subscription's program or the saved key's provider serves. */
function modelOptions(
  view: ModelKeyView,
  programs: ModelKeyProgramsView | undefined,
  liveModels: ModelListView | undefined,
): ModelOption[] {
  if (view.use === "claude-subscription" || view.use === "chatgpt-subscription") {
    const program = programs?.[view.use === "claude-subscription" ? "claude" : "chatgpt"];
    if (!program) return [];
    if (program.model_choices?.length)
      return program.model_choices.map((choice) => ({
        name: choice.name,
        shown: choice.shown ?? choice.name,
      }));
    return (program.models ?? []).map((name) => ({ name, shown: name }));
  }
  if (view.use === "own-key" && view.provider) {
    if (liveModels?.models?.length) {
      const seen = new Set<string>();
      const merged: ModelOption[] = [];
      const push = (name: string, shown: string) => {
        if (seen.has(name)) return;
        seen.add(name);
        merged.push({ name, shown });
      };
      if (view.model) {
        const match = liveModels.models.find((choice) => choice.name === view.model);
        push(view.model, match?.shown ?? view.model);
      }
      for (const choice of liveModels.models) {
        push(choice.name, choice.shown ?? choice.name);
      }
      return merged;
    }
    const provider = view.providers.find((each) => each.name === view.provider);
    const models = provider?.models ?? [];
    const listed = view.model && !models.includes(view.model) ? [view.model, ...models] : models;
    return listed.map((name) => ({ name, shown: name }));
  }
  return [];
}

function modelLabel(view: ModelKeyView, options: ModelOption[], current: string | null): string {
  if (view.use === "atlas-key") return "Atlas AI";
  const shown = options.find((option) => option.name === current)?.shown;
  if (shown) return shown;
  if (current) return current;
  if (view.use === "chatgpt-subscription") return "ChatGPT";
  if (view.use === "claude-subscription") return "Claude";
  return "Choose a model";
}
