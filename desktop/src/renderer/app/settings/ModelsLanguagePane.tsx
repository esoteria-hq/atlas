// Settings › Models › Language: subscriptions and API key providers.
import { ServiceMark } from "./ServiceMark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type {
  AtPlanLimit,
  ModelKeyProgramsView,
  ModelKeySaveParams,
  ModelKeyView,
  ModelProviderView,
  ReasoningEffort,
} from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import {
  MODEL_KEY,
  type ModelsAsked,
  modelKeyQuery,
  modelListQuery,
  programsQuery,
} from "../../api/model-key";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { useTimer } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { BackgroundModelSection } from "./BackgroundModelSection";
import { isModelServer, LEAST_KEY, typedAddress } from "./KeyForm";
import { LocalServerRow, UsageSummary } from "./ModelsLocalServerCard";
import { ModelPicker } from "./ModelPicker";
import { CUSTOM_VALUE, mergeModelChoices, MODEL_INPUT } from "./model-fields";
import { accountWords, chosenAccount } from "./PlanAccount";
import { BOX, Commands, Group, LIT, NotReady, Segmented, StatusDot, TWO } from "./settings-parts";
import { SubagentModelSection } from "./SubagentModelSection";
import { SubscriptionFallbackBar } from "./SubscriptionFallbackBar";
import { SubscriptionRow } from "./SubscriptionRow";
import { FIELD_GROUP } from "../../components/ui/field";

export function LanguagePane() {
  const engine = useEngine();
  const read = useQuery(modelKeyQuery(engine));
  const programs = useQuery(programsQuery(engine)).data;
  const shown = read.data;
  const [openId, setOpenId] = useState<string | null>(null);
  if (!shown) return <NotReady failed={read.isError} onRetry={() => void read.refetch()} />;
  const showPlans = shown.plan === null || shown.subscription !== null;
  const keyProviders = shown.providers.filter((p) => !isModelServer(p));
  const serverProvider = shown.providers.find(isModelServer) ?? null;
  const toggle = (id: string) => setOpenId((prev) => (prev === id ? null : id));

  return (
    <>
      <ActiveLanguageBar shown={shown} programs={programs} />
      {showPlans && (
        <Group title="Subscriptions" anchor="plan">
          <div className={cn(BOX, TWO)}>
            {(["chatgpt", "claude"] as const).map((name) => (
              <SubscriptionRow
                key={name}
                shown={shown}
                name={name}
                programData={programs?.[name]}
                account={
                  shown.subscription?.name === name
                    ? chosenAccount(shown, programs)
                    : accountWords(name, programs?.[name].account)
                }
                open={openId === `sub:${name}`}
                onToggle={() => toggle(`sub:${name}`)}
                onClose={() => setOpenId(null)}
              />
            ))}
          </div>
        </Group>
      )}
      <Group title="API providers & local" anchor="own-key">
        <div className={cn(BOX, TWO)}>
          {keyProviders.map((provider) => (
            <ApiProviderRow
              key={provider.name}
              shown={shown}
              provider={provider}
              open={openId === provider.name}
              onToggle={() => toggle(provider.name)}
              onClose={() => setOpenId(null)}
            />
          ))}
          {serverProvider && (
            <LocalServerRow
              shown={shown}
              provider={serverProvider}
              open={openId === "model-server"}
              onToggle={() => toggle("model-server")}
              onClose={() => setOpenId(null)}
            />
          )}
        </div>
      </Group>
      <div className="set-pair">
        <SubagentModelSection shown={shown} programs={programs} />
        <BackgroundModelSection shown={shown} programs={programs} />
      </div>
      <UsageSummary />
    </>
  );
}

const ALL_EFFORT_OPTIONS: readonly { value: ReasoningEffort; label: string }[] = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "xhigh", label: "XHigh" },
  { value: "max", label: "Max" },
  { value: "ultra", label: "Ultra" },
];

const AT_LIMIT: readonly { value: AtPlanLimit; label: string }[] = [
  { value: "switch", label: "Switch" },
  { value: "wait", label: "Wait" },
  { value: "ask", label: "Ask me" },
];
const AT_LIMIT_WORDS: Record<AtPlanLimit, string> = {
  switch: "Your other plan answers. With none left, chats wait and carry on by themselves.",
  wait: "Chats wait for the plan to reset, then carry on by themselves.",
  ask: "Chats stop and ask you what to do.",
};

const DEFAULT_EFFORT_VALUES: readonly ReasoningEffort[] = ["low", "medium", "high", "max"];

function activeEffortOptions(
  shown: ModelKeyView,
  programs: ModelKeyProgramsView | undefined,
): readonly { value: ReasoningEffort; label: string }[] {
  const current = shown.effort ?? "high";
  const sub = shown.subscription;
  if (sub) {
    const choices = programs?.[sub.name].model_choices ?? [];
    const choice = sub.model
      ? choices.find((each) => each.name === sub.model)
      : (choices.find((each) => each.recommended) ?? choices[0]);
    const supported = choice?.efforts;
    if (supported && supported.length > 0) {
      const allowed = new Set<ReasoningEffort>([...supported, current]);
      return ALL_EFFORT_OPTIONS.filter((option) => allowed.has(option.value));
    }
  }
  const allowed = new Set<ReasoningEffort>([...DEFAULT_EFFORT_VALUES, current]);
  return ALL_EFFORT_OPTIONS.filter((option) => allowed.has(option.value));
}

function ActiveLanguageBar({
  shown,
  programs,
}: {
  shown: ModelKeyView;
  programs: ModelKeyProgramsView | undefined;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const [busy, setBusy] = useState(false);
  const provider = shown.providers.find((p) => p.name === shown.provider);
  const effortOptions = activeEffortOptions(shown, programs);

  const settle = (next: ModelKeyView | AlreadyDone) => {
    if (next instanceof AlreadyDone) void queries.invalidateQueries({ queryKey: MODEL_KEY });
    else queries.setQueryData(MODEL_KEY, next);
  };

  const leave = async () => {
    setBusy(true);
    const done = await attempt(engine.once("model_key.leave_subscription", {}));
    setBusy(false);
    if (!done.ok) toast(reason(done.error));
    else settle(done.value);
  };

  const remove = async () => {
    setBusy(true);
    const done = await attempt(engine.once("model_key.remove", {}));
    setBusy(false);
    if (!done.ok) toast(reason(done.error));
    else settle(done.value);
  };

  const changeEffort = async (effort: ReasoningEffort) => {
    setBusy(true);
    const done = await attempt(engine.once("model_key.set_effort", { effort }));
    setBusy(false);
    if (!done.ok) toast(reason(done.error));
    else settle(done.value);
  };

  const swap = async () => {
    setBusy(true);
    const done = await attempt(engine.once("model_key.swap_subscriptions", {}));
    setBusy(false);
    if (!done.ok) toast(reason(done.error));
    else settle(done.value);
  };

  const atLimit = shown.waterfall?.at_limit ?? "switch";
  const changeAtLimit = async (choice: AtPlanLimit) => {
    setBusy(true);
    const done = await attempt(engine.once("model_key.set_at_limit", { at_limit: choice }));
    setBusy(false);
    if (!done.ok) toast(reason(done.error));
    else settle(done.value);
  };

  const revokePaid = async () => {
    setBusy(true);
    const done = await attempt(engine.once("model_key.revoke_paid_fallback", {}));
    setBusy(false);
    if (!done.ok) toast(reason(done.error));
    else settle(done.value);
  };

  let heading = "Atlas's AI";
  let detail = shown.plan === null ? "Default engine key" : "Included in your plan";
  let tone: "ok" | "warn" | "muted" = "ok";

  if (shown.use === "claude-subscription" || shown.use === "chatgpt-subscription") {
    const plan = shown.use === "claude-subscription" ? "Claude" : "ChatGPT";
    const chosenModel = shown.subscription?.model;
    heading = chosenModel ? `${plan} · ${chosenModel}` : `${plan} subscription`;
    detail = shown.subscription?.note ?? "Running on your subscription";
  } else if (shown.use === "own-key") {
    const label = provider ? (isModelServer(provider) ? "Local server" : provider.shown) : "Key";
    heading = shown.model ? `${label} · ${shown.model}` : label;
    detail = shown.address ? typedAddress(shown.address) : "Connected";
  } else if (shown.use === "needs-key") {
    heading = "Not connected";
    detail = "Connect a subscription or API provider below";
    tone = "muted";
  } else if (shown.use === "key-refused") {
    heading = shown.model ? `${provider?.shown ?? "Key"} · ${shown.model}` : "Key refused";
    detail = shown.refused ?? "Provider refused this key";
    tone = "warn";
  }

  return (
    <div className={LIT}>
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-meta text-ink-3">Active model</span>
          <span className="truncate text-title font-medium text-ink">{heading}</span>
          {detail && <span className="text-faint text-ink-3">{detail}</span>}
        </div>
        <div className="flex items-center gap-2.5">
          <StatusDot tone={tone}>
            {tone === "ok" ? "Connected" : tone === "warn" ? "Needs key" : "Inactive"}
          </StatusDot>
          {shown.subscription && !shown.subscription.in_config && (
            <Button
              size="sm"
              variant="quiet"
              disabled={busy || offline}
              onClick={() => void leave()}
            >
              Disconnect
            </Button>
          )}
          {!shown.subscription && shown.provider && (
            <Button
              size="sm"
              variant="quiet"
              disabled={busy || offline}
              onClick={() => void remove()}
            >
              Disconnect
            </Button>
          )}
        </div>
      </div>
      <SubscriptionFallbackBar
        shown={shown}
        busy={busy}
        offline={offline}
        onSwap={() => void swap()}
        onRevokePaid={() => void revokePaid()}
      />
      {shown.subscription && (
        <div
          data-ui-anchor="at-plan-limit"
          className="flex flex-wrap items-center justify-between gap-3 border-t border-hair-2 px-5 py-3"
        >
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="text-meta font-medium text-ink-2">When a plan runs out</span>
            <span className="text-faint text-ink-3">{AT_LIMIT_WORDS[atLimit]}</span>
          </span>
          <Segmented
            label="When a plan runs out"
            value={atLimit}
            options={AT_LIMIT}
            size="sm"
            disabled={busy || offline}
            onChange={(choice) => void changeAtLimit(choice)}
          />
        </div>
      )}
      <div
        data-ui-anchor="reasoning-effort"
        className="flex flex-wrap items-center justify-between gap-3 border-t border-hair-2 px-5 py-3"
      >
        <span className="text-meta font-medium text-ink-2">Reasoning effort</span>
        <Segmented
          label="Reasoning effort"
          value={shown.effort ?? "high"}
          options={effortOptions}
          size="sm"
          disabled={busy || offline}
          onChange={(effort) => void changeEffort(effort)}
        />
      </div>
    </div>
  );
}

function ApiProviderRow({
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
  const saved = shown.provider === provider.name;
  const active = saved && shown.use === "own-key";

  return (
    <div data-ui-anchor={`provider-${provider.name}`}>
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="group flex min-h-[56px] w-full items-center gap-3.5 px-4 py-2.5 text-left transition-colors hover:bg-paper"
      >
        <ServiceMark name={provider.shown} />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="flex items-center gap-2 text-body font-medium text-ink">
            {provider.shown}
            {active && <Chip tone="ok">Active</Chip>}
          </span>
          {saved && shown.model && (
            <span className="truncate text-faint text-ink-3">{shown.model}</span>
          )}
        </span>
        <span className="flex flex-none items-center gap-2.5">
          <StatusDot tone={saved && !shown.refused ? "ok" : saved ? "warn" : "muted"}>
            {saved && !shown.refused ? "Connected" : saved ? "Key refused" : "Connect"}
          </StatusDot>
          <Icon
            name="chev"
            size="xs"
            className={cn("text-ink-4 transition-transform", open && "rotate-90")}
          />
        </span>
      </button>
      {open && <ApiProviderForm shown={shown} provider={provider} onClose={onClose} />}
    </div>
  );
}

function ApiProviderForm({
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
  const saved = shown.provider === provider.name;
  const active = saved && shown.use === "own-key";
  const initialModel = saved && shown.model ? shown.model : (provider.models[0] ?? "");
  const [apiKey, setApiKey] = useState("");
  const [selected, setSelected] = useState(initialModel);
  const [customModel, setCustomModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [asked, setAsked] = useState<ModelsAsked>({ key: "", address: "", asked: 0 });
  const settle = useTimer();

  const list = useQuery(modelListQuery({ engine, provider: provider.name, asked, server: false }));

  const choices = mergeModelChoices(
    list.data?.models,
    list.data?.listed ? [] : provider.models,
    selected,
  );
  const effectiveModel = selected === CUSTOM_VALUE ? customModel.trim() : selected.trim();

  const save = async (keepSubscription: boolean) => {
    if (!effectiveModel) {
      setProblem("Choose or enter a model ID.");
      return;
    }
    if (!saved && apiKey.trim().length < LEAST_KEY) {
      setProblem(`Paste your ${provider.shown} API key.`);
      return;
    }
    setBusy(true);
    setProblem(null);
    const params: ModelKeySaveParams = {
      provider: provider.name,
      model: effectiveModel,
      key: apiKey.trim() || null,
      ...(keepSubscription ? { keep_subscription: true } : {}),
    };
    const done = await attempt(engine.once("model_key.save", params));
    setBusy(false);
    if (!done.ok) {
      setProblem(reason(done.error));
      return;
    }
    if (done.value instanceof AlreadyDone) void queries.invalidateQueries({ queryKey: MODEL_KEY });
    else queries.setQueryData(MODEL_KEY, done.value);
    setApiKey("");
    toast(`Connected ${provider.shown} (${effectiveModel}).`);
    onClose();
  };

  const activate = async () => {
    setBusy(true);
    setProblem(null);
    const done = await attempt(engine.once("model_key.leave_subscription", {}));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else {
      if (done.value instanceof AlreadyDone)
        void queries.invalidateQueries({ queryKey: MODEL_KEY });
      else queries.setQueryData(MODEL_KEY, done.value);
      toast(`Switched to ${provider.shown}.`);
      onClose();
    }
  };

  const disconnect = async () => {
    setBusy(true);
    setProblem(null);
    const done = await attempt(engine.once("model_key.remove", {}));
    setBusy(false);
    if (!done.ok) setProblem(reason(done.error));
    else {
      if (done.value instanceof AlreadyDone)
        void queries.invalidateQueries({ queryKey: MODEL_KEY });
      else queries.setQueryData(MODEL_KEY, done.value);
      toast(`Disconnected ${provider.shown}.`);
      onClose();
    }
  };

  return (
    <form
      autoComplete="off"
      className="flex flex-col gap-3 border-t border-hair-2 bg-paper px-4 py-3.5"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        void save(false);
      }}
    >
      <div className="grid grid-cols-2 gap-3 max-[560px]:grid-cols-1">
        <label className={FIELD_GROUP}>
          <span className="flex items-center justify-between">
            <span>API key</span>
            {provider.keys_page && (
              <button
                data-raw="word"
                type="button"
                className="cursor-pointer border-0 bg-transparent p-0 text-faint font-normal text-ink-3 underline hover:text-ink"
                onClick={() => {
                  if (provider.keys_page) window.atlas.links.open(provider.keys_page);
                }}
              >
                Get key
              </button>
            )}
          </span>
          <input
            aria-label={`${provider.shown} key`}
            className={`${MODEL_INPUT} font-mono`}
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={apiKey}
            disabled={busy}
            placeholder={saved ? "Saved (paste to replace)" : `Paste ${provider.shown} key`}
            onChange={(event) => {
              const next = event.target.value;
              setApiKey(next);
              settle.start(500, () =>
                setAsked((prev) => ({
                  key: next.trim().length >= LEAST_KEY ? next.trim() : "",
                  address: "",
                  asked: prev.asked + 1,
                  refresh: false,
                })),
              );
            }}
          />
        </label>
        <ModelPicker
          label={`${provider.shown} model`}
          filterLabel={`Filter ${provider.shown} models`}
          refreshLabel={`Refresh ${provider.shown} models`}
          choices={choices}
          value={selected}
          onChange={setSelected}
          disabled={busy}
          refreshing={list.isFetching}
          refreshDisabled={offline}
          onRefresh={() =>
            setAsked((prev) => ({
              key: apiKey.trim().length >= LEAST_KEY ? apiKey.trim() : prev.key,
              address: "",
              asked: prev.asked + 1,
              refresh: true,
            }))
          }
          listedNote={list.data?.listed ? `${choices.length} live` : null}
        />
      </div>
      {selected === CUSTOM_VALUE && (
        <label className={FIELD_GROUP}>
          <span>Custom model ID</span>
          <input
            aria-label={`${provider.shown} custom model`}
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
          <Commands words={problem} />
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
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
          {shown.subscription !== null && (
            <Button
              type="button"
              size="sm"
              variant="quiet"
              disabled={busy || offline}
              onClick={() => void save(true)}
            >
              Keep subscription &amp; save
            </Button>
          )}
        </div>
        <div className="flex items-center gap-2">
          {saved && !active && (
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
            {busy ? "Checking…" : saved ? "Save" : "Connect"}
          </Button>
        </div>
      </div>
    </form>
  );
}
