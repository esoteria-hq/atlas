// Settings › Models › Language: subscriptions and API key providers.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type {
  ModelKeySaveParams,
  ModelKeyView,
  ModelProviderView,
  ReasoningEffort,
  SignInFolder,
  SubscriptionName,
} from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import {
  MODEL_KEY,
  type ModelsAsked,
  modelKeyQuery,
  modelListQuery,
  PROGRAMS,
  programsQuery,
} from "../../api/model-key";
import { ClaudeRiskBadge, ClaudeRiskNotice } from "../../components/claude-risk";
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
import { CUSTOM_VALUE, MODEL_INPUT, MODEL_SELECT } from "./model-fields";
import { accountWords, chosenAccount, ForAtlasRow, PLAN_PROGRAM } from "./PlanAccount";
import { BOX, Commands, Group, NotReady, ROWS, Segmented, StatusDot } from "./settings-parts";
import { SubagentModelSection } from "./SubagentModelSection";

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
      <ActiveLanguageBar shown={shown} />
      {showPlans && (
        <Group title="Subscriptions" anchor="plan">
          <div className={BOX}>
            {(["chatgpt", "claude"] as const).map((name) => (
              <SubscriptionRow
                key={name}
                shown={shown}
                name={name}
                suggested={programs?.[name].models ?? []}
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
        <div className={BOX}>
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
      <SubagentModelSection shown={shown} programs={programs} />
      <BackgroundModelSection shown={shown} />
      <UsageSummary />
    </>
  );
}

const EFFORT_OPTIONS: readonly { value: ReasoningEffort; label: string }[] = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "max", label: "Max" },
];

function ActiveLanguageBar({ shown }: { shown: ModelKeyView }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const [busy, setBusy] = useState(false);
  const provider = shown.providers.find((p) => p.name === shown.provider);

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
    <div className="overflow-hidden rounded-sheet bg-paper shadow-[inset_0_0_0_1px_var(--color-hair)]">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-faint font-medium text-ink-3">Active model</span>
          <span className="truncate text-body font-medium text-ink">{heading}</span>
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
      <div
        data-ui-anchor="reasoning-effort"
        className="flex flex-wrap items-center justify-between gap-3 border-t border-hair-2 px-4 py-2.5"
      >
        <span className="text-meta font-medium text-ink-2">Reasoning effort</span>
        <Segmented
          label="Reasoning effort"
          value={shown.effort ?? "high"}
          options={EFFORT_OPTIONS}
          size="sm"
          disabled={busy || offline}
          onChange={(effort) => void changeEffort(effort)}
        />
      </div>
    </div>
  );
}

function SubscriptionRow({
  shown,
  name,
  suggested,
  account,
  open,
  onToggle,
  onClose,
}: {
  shown: ModelKeyView;
  name: SubscriptionName;
  suggested: readonly string[];
  account: string | null;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
}) {
  const active = shown.subscription?.name === name;
  const savedModel = active ? (shown.subscription?.model ?? "") : "";
  const { plan, program } = PLAN_PROGRAM[name];
  const subtitle = active
    ? [savedModel || "Default model", account].filter(Boolean).join(" · ")
    : account || `${program} on this computer`;

  return (
    <div data-ui-anchor={`sub-${name}`}>
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-paper"
      >
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="flex flex-wrap items-center gap-2 text-body font-medium text-ink">
            {plan}
            {active && <Chip tone="ok">Active</Chip>}
            {name === "claude" && <ClaudeRiskBadge />}
          </span>
          <span className="truncate text-faint text-ink-3">{subtitle}</span>
        </span>
        <span className="flex flex-none items-center gap-2.5">
          <StatusDot tone={active ? "ok" : "muted"}>{active ? "Connected" : "Connect"}</StatusDot>
          <Icon
            name="chev"
            size="xs"
            className={cn("text-ink-4 transition-transform", open && "rotate-90")}
          />
        </span>
      </button>
      {open && (
        <SubscriptionForm
          shown={shown}
          name={name}
          suggested={suggested}
          savedModel={savedModel}
          onClose={onClose}
        />
      )}
    </div>
  );
}

function SubscriptionForm({
  shown,
  name,
  suggested,
  savedModel,
  onClose,
}: {
  shown: ModelKeyView;
  name: SubscriptionName;
  suggested: readonly string[];
  savedModel: string;
  onClose: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const active = shown.subscription?.name === name;
  const options = Array.from(new Set([...(savedModel ? [savedModel] : []), ...suggested]));
  const [selected, setSelected] = useState(savedModel);
  const [customModel, setCustomModel] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { plan, program } = PLAN_PROGRAM[name];

  const effectiveModel = selected === CUSTOM_VALUE ? customModel.trim() : selected.trim();

  const apply = async (how: { token?: string; sign_in?: SignInFolder } = {}) => {
    setBusy(true);
    setProblem(null);
    const params = {
      name,
      ...how,
      ...(effectiveModel ? { model: effectiveModel } : { model: null }),
    };
    const used = await attempt(engine.once("model_key.use_subscription", params));
    void queries.invalidateQueries({ queryKey: PROGRAMS });
    setBusy(false);
    if (!used.ok) {
      setProblem(reason(used.error));
      return;
    }
    if (used.value instanceof AlreadyDone) void queries.invalidateQueries({ queryKey: MODEL_KEY });
    else queries.setQueryData(MODEL_KEY, used.value);
    toast(
      effectiveModel ? `Connected ${plan} (${effectiveModel}).` : `Connected ${plan} subscription.`,
    );
    onClose();
  };

  const disconnect = async () => {
    setBusy(true);
    setProblem(null);
    const done = await attempt(engine.once("model_key.leave_subscription", {}));
    setBusy(false);
    if (!done.ok) {
      setProblem(reason(done.error));
      return;
    }
    if (done.value instanceof AlreadyDone) void queries.invalidateQueries({ queryKey: MODEL_KEY });
    else queries.setQueryData(MODEL_KEY, done.value);
    toast(`Disconnected ${plan}.`);
    onClose();
  };

  return (
    <form
      autoComplete="off"
      className="flex flex-col gap-3 border-t border-hair-2 bg-paper px-4 py-3.5"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        const sent = token.trim();
        setToken("");
        void apply(sent ? { token: sent } : { sign_in: "program" });
      }}
    >
      {name === "claude" && <ClaudeRiskNotice />}
      <div className="grid grid-cols-2 gap-3 max-[560px]:grid-cols-1">
        <label className="flex flex-col gap-1">
          <span className="text-faint font-medium text-ink-3">Model</span>
          <select
            aria-label={`${plan} model`}
            className={MODEL_SELECT}
            value={selected}
            disabled={busy}
            onChange={(event) => setSelected(event.target.value)}
          >
            <option value="">Default ({program})</option>
            {options.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
            <option value={CUSTOM_VALUE}>Custom model ID…</option>
          </select>
        </label>
        {selected === CUSTOM_VALUE ? (
          <label className="flex flex-col gap-1">
            <span className="text-faint font-medium text-ink-3">Custom model ID</span>
            <input
              aria-label={`${plan} custom model`}
              className={`${MODEL_INPUT} font-mono`}
              type="text"
              spellCheck={false}
              value={customModel}
              disabled={busy}
              placeholder={options[0] ?? "Enter model ID"}
              onChange={(event) => setCustomModel(event.target.value)}
            />
          </label>
        ) : name === "claude" ? (
          <label className="flex flex-col gap-1">
            <span className="text-faint font-medium text-ink-3">
              Setup token (optional, servers)
            </span>
            <input
              aria-label="Sign-in token"
              className={`${MODEL_INPUT} font-mono`}
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={token}
              disabled={busy}
              placeholder="claude setup-token"
              onChange={(event) => setToken(event.target.value)}
            />
          </label>
        ) : (
          <div />
        )}
      </div>
      <ul className={ROWS}>
        <ForAtlasRow
          name={name}
          shown={shown}
          busy={busy}
          onUse={(signIn) => apply({ sign_in: signIn })}
          onProblem={setProblem}
        />
      </ul>
      {problem && (
        <p role="alert" className="m-0 text-faint text-ink-2">
          <Commands words={problem} />
        </p>
      )}
      <div className="flex items-center justify-between gap-2">
        <div>
          {active && !shown.subscription?.in_config && (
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
          {busy ? "Connecting…" : active ? "Save" : "Connect"}
        </Button>
      </div>
    </form>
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
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-paper"
      >
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="flex items-center gap-2 text-body font-medium text-ink">
            {provider.shown}
            {active && <Chip tone="ok">Active</Chip>}
          </span>
          <span className="truncate text-faint text-ink-3">
            {saved && shown.model ? shown.model : "Not connected"}
          </span>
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
  const [filter, setFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [asked, setAsked] = useState<ModelsAsked>({ key: "", address: "", asked: 0 });
  const settle = useTimer();

  const list = useQuery(modelListQuery({ engine, provider: provider.name, asked, server: false }));

  const fetched = list.data?.models.map((m) => m.name) ?? [];
  const options = Array.from(
    new Set([...(initialModel ? [initialModel] : []), ...fetched, ...provider.models]),
  );
  const needle = filter.trim().toLowerCase();
  const matched = needle ? options.filter((m) => m.toLowerCase().includes(needle)) : options;
  const shownOptions =
    selected !== CUSTOM_VALUE && selected && !matched.includes(selected)
      ? [selected, ...matched]
      : matched;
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
        <label className="flex flex-col gap-1">
          <span className="flex items-center justify-between text-faint font-medium text-ink-3">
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
                })),
              );
            }}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-faint font-medium text-ink-3">Model</span>
          <select
            aria-label={`${provider.shown} model`}
            className={MODEL_SELECT}
            value={selected}
            disabled={busy}
            onChange={(event) => setSelected(event.target.value)}
          >
            {shownOptions.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
            <option value={CUSTOM_VALUE}>Custom model ID…</option>
          </select>
        </label>
      </div>
      {options.length > 12 && (
        <input
          aria-label={`Filter ${provider.shown} models`}
          className={MODEL_INPUT}
          type="search"
          spellCheck={false}
          value={filter}
          disabled={busy}
          placeholder={`Filter ${options.length} models…`}
          onChange={(event) => {
            const next = event.target.value;
            setFilter(next);
            const q = next.trim().toLowerCase();
            if (q && selected !== CUSTOM_VALUE && !selected.toLowerCase().includes(q)) {
              const first = options.find((m) => m.toLowerCase().includes(q));
              if (first) setSelected(first);
            }
          }}
        />
      )}
      {selected === CUSTOM_VALUE && (
        <label className="flex flex-col gap-1">
          <span className="text-faint font-medium text-ink-3">Custom model ID</span>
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
