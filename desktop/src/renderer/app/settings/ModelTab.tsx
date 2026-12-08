// Settings › Model: whose AI Atlas runs on. Atlas's own, included in the Plan, the user's own
// key to OpenAI, Anthropic, OpenRouter, DeepSeek, Kimi or Gemini, with the model they choose
// from those the provider serves that key (`ModelChoice`) and a provider's free tier said
// beside its key box, or for their chats a subscription of the user's own.
// Four groups: Runs on, its one row; Claude subscription and ChatGPT subscription,
// offered where no gateway names a Plan (the engine is the user's own), each Use it checking the
// user's own Claude Code or Codex is signed in (`model_key.use_subscription`) and saying plainly
// what's missing, Claude's with a masked box for a token from `claude setup-token` on a server;
// then Your own key, each field a row of its box, its providers ending with My own model: the
// user's own model server (Ollama, LM Studio, llama.cpp, vLLM) by its address and model, a key only
// if it asks for one, the server checked before it is kept and the engine's notes on what Atlas
// can't do on the model said in Runs on. A key or token goes in a masked box, is checked
// before it is kept, and never comes back: the section shows only the provider, the model and when
// it was saved. A key typed stays in its box until Save keeps it, and goes when the provider
// changes. Changing only the model leaves the key box empty to keep the saved key, which the
// engine checks again (a server's only at the same address). On the own-key plan, no key (or a
// refused one) says plainly that Atlas waits for one; where no gateway names a Plan, Atlas's AI is
// the key file's, and with none there Atlas waits for a key or a subscription. Each subscription
// names the account its program is signed in to, and offers An account for Atlas alone
// (`PlanAccount`). Remove key goes back to Atlas's AI (`model_key.remove`); choosing one
// subscription leaves the other; saving a key, or Stop using, switches the chats back from a
// subscription (`model_key.leave_subscription`).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, Fragment, useState } from "react";
import type {
  ModelKeySaveParams,
  ModelKeyView,
  ModelProviderName,
  ModelProviderView,
  SignInFolder,
  SubscriptionName,
} from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import {
  localServersQuery,
  MODEL_KEY,
  type ModelsAsked,
  modelKeyQuery,
  modelListQuery,
  PROGRAMS,
  programsQuery,
} from "../../api/model-key";
import { dayOf } from "../../api/plan";
import { useEngineComputer } from "../../api/self-hosted";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useTimer } from "../../lib/timers";
import { useOffline } from "../../store/reach";
import { type ChosenModel, choicesOf, ModelChoice, modelWords } from "./ModelChoice";
import { accountWords, capital, chosenAccount, ForAtlasRow, PLAN_PROGRAM } from "./PlanAccount";
import { SettingsFrame } from "./SettingsPage";
import { FIELD, Group, NOTE, NotReady, Row, ROWS } from "./settings-parts";

/** The fewest characters of a key the engine takes (`store.model_keys.LEAST_KEY`): a shorter one
 * typed so far lists nothing with it. */
const LEAST_KEY = 8;

const MODEL_SERVER = "model-server" satisfies ModelProviderName;

export const isModelServer = (provider: Pick<ModelProviderView, "name">): boolean =>
  provider.name === MODEL_SERVER;

const typedAddress = (kept: string): string => kept.replace(/\/v1\/?$/, "");

export function ModelTab() {
  const engine = useEngine();
  const read = useQuery(modelKeyQuery(engine));
  const shown = read.data;
  return (
    <SettingsFrame tab="model">
      {!shown ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : (
        <>
          <Group title="Runs on">
            <ul className={ROWS}>
              <UseRow shown={shown} />
            </ul>
          </Group>
          {(shown.plan === null || shown.subscription) && (
            <>
              <ClaudeForm shown={shown} />
              <ChatGptForm shown={shown} />
              <p className={NOTE}>
                Atlas's work on your Claude or ChatGPT subscription counts toward that plan's usage
                limits, as Claude Code's and Codex's own does.
              </p>
            </>
          )}
          <KeyForm shown={shown} />
          <p className={NOTE}>
            Atlas checks the key with its provider, or tries your own model, before keeping it. A
            provider bills you for what Atlas uses; your own model costs nothing. The key is kept
            sealed and never shown again.
          </p>
          <BackgroundModelSection shown={shown} />
          <UsageSection />
        </>
      )}
    </SettingsFrame>
  );
}

function UsageSection() {
  const engine = useEngine();
  const usage = useQuery({
    queryKey: ["profile-costs"],
    queryFn: () => engine.request("cost.read", {}),
  });
  const data = usage.data;
  if (!data) return null;
  const input = data.input_tokens ?? 0;
  const cached = data.cached_tokens ?? 0;
  const output = data.output_tokens ?? 0;
  const reasoning = data.reasoning_tokens ?? 0;
  const total = input + output;
  const billed = data.model_billed_usd;
  return (
    <Group title="Usage">
      <ul className={ROWS}>
        <Row title="Recorded tokens">
          <span className="text-meta text-ink-2 tabular-nums">
            {total > 0
              ? `${input.toLocaleString("en-US")} in · ${cached.toLocaleString("en-US")} cached · ${output.toLocaleString("en-US")} out${reasoning > 0 ? ` · ${reasoning.toLocaleString("en-US")} reasoning` : ""}`
              : "None recorded yet"}
          </span>
        </Row>
        {billed > 0 && (
          <Row title="Recorded model spend">
            <span className="text-meta text-ink-2 tabular-nums">${billed.toFixed(4)}</span>
          </Row>
        )}
      </ul>
    </Group>
  );
}

function UseRow({ shown }: { shown: ModelKeyView }) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const queries = useQueryClient();
  const offline = useOffline();
  const programs = useQuery({
    ...programsQuery(engine),
    enabled: shown.subscription !== null,
  }).data;
  const [busy, setBusy] = useState(false);
  const provider = shown.providers.find((each) => each.name === shown.provider);
  const yours = provider && shown.model ? `${provider.shown} · ${shown.model}` : "";
  const remove = async () => {
    setBusy(true);
    const removed = await attempt(engine.once("model_key.remove", {}));
    if (removed.ok) queries.setQueryData(MODEL_KEY, removed.value);
    else toast(reason(removed.error));
    setBusy(false);
  };
  const leave = async () => {
    setBusy(true);
    const left = await attempt(engine.once("model_key.leave_subscription", {}));
    if (left.ok) queries.setQueryData(MODEL_KEY, left.value);
    else toast(reason(left.error));
    setBusy(false);
  };
  const server = provider !== undefined && isModelServer(provider);
  const removeButton = shown.provider && (
    <Button size="sm" variant="quiet" disabled={busy || offline} onClick={() => void remove()}>
      {server ? "Remove" : "Remove key"}
    </Button>
  );
  switch (shown.use) {
    case "claude-subscription":
    case "chatgpt-subscription": {
      const subscription = shown.subscription;
      const how = subscription?.sign_in === "token" ? ", signed in with your token" : "";
      const account = chosenAccount(shown, programs);
      const other = server
        ? "Looking at pictures, coding jobs and reruns run on your own model."
        : provider
          ? `Looking at pictures, coding jobs and reruns run on your ${provider.shown} key.`
          : "Only looking at pictures, coding jobs and reruns still need an AI key below.";
      const { plan, program } =
        PLAN_PROGRAM[shown.use === "claude-subscription" ? "claude" : "chatgpt"];
      const runsOn = account
        ? `${account}, through ${program} on ${computer}`
        : `your ${plan} plan through ${program} on ${computer}`;
      const note = subscription?.note ? ` ${subscription.note}` : "";
      return (
        <Row
          title={`Your ${plan} subscription`}
          sub={`Your chats and Atlas's work run on ${runsOn}${how}. ${other}${note}`}
        >
          {!subscription?.in_config && (
            <Button
              size="sm"
              variant="quiet"
              disabled={busy || offline}
              onClick={() => void leave()}
            >
              Stop using
            </Button>
          )}
        </Row>
      );
    }
    case "atlas-key":
      return (
        <Row
          title="Atlas's AI"
          sub={
            shown.refused
              ? `${shown.refused} Until then Atlas runs on its own AI.`
              : shown.plan === null
                ? "On the AI key this Atlas was set up with."
                : "Included in your plan."
          }
        >
          {removeButton}
        </Row>
      );
    case "own-key":
      if (server)
        return (
          <Row
            title="Your own model"
            sub={
              <>
                {`${shown.model ?? ""} at ${typedAddress(shown.address ?? "")}. Saved ${shown.saved_at ? dayOf(shown.saved_at) : ""}.`}
                {shown.notes.map((note) => (
                  <span key={note} className="block">
                    {note}
                  </span>
                ))}
              </>
            }
          >
            {removeButton}
          </Row>
        );
      return (
        <Row
          title="Your own key"
          sub={`${yours}. Saved ${shown.saved_at ? dayOf(shown.saved_at) : ""}.`}
        >
          {removeButton}
        </Row>
      );
    case "needs-key":
      return (
        <Row
          title="No key yet"
          sub={
            shown.plan === null
              ? "Add an AI key below, or choose your Claude or ChatGPT subscription. Atlas waits until then."
              : "Your plan runs on your own AI key. Atlas waits until you add one below."
          }
        />
      );
    case "key-refused":
      return (
        <Row title="Your key was refused" sub={`${yours}. ${shown.refused ?? ""}`}>
          {removeButton}
        </Row>
      );
  }
}

/** Choosing the `name` subscription: the engine checks its program is signed in where it's told
 * (`how`: a pasted token, the program's own sign-in, the one for Atlas alone, or, sent empty, as it
 * signed in before), then the chats run on it. The accounts read again, as the choice names one. */
function useSubscription(name: SubscriptionName) {
  const engine = useEngine();
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const choose = async (how: { token?: string; sign_in?: SignInFolder }) => {
    setBusy(true);
    setProblem(null);
    const used = await attempt(engine.once("model_key.use_subscription", { name, ...how }));
    void queries.invalidateQueries({ queryKey: PROGRAMS });
    if (used.ok) {
      queries.setQueryData(MODEL_KEY, used.value);
      toast(`Atlas now runs on your ${PLAN_PROGRAM[name].plan} subscription.`);
    } else setProblem(reason(used.error));
    setBusy(false);
  };
  return { busy, problem, setProblem, choose };
}

/** Use my … subscription: the account the program on the engine's computer is signed in to, as
 * it says, and Use it, which runs the chats on that sign-in (Check again once they do). */
function ProgramRow({
  name,
  shown,
  busy,
  plans,
}: {
  name: SubscriptionName;
  shown: ModelKeyView;
  busy: boolean;
  /** What the row says with no account named: the plans the subscription runs on. */
  plans: string;
}) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const offline = useOffline();
  const programs = useQuery(programsQuery(engine)).data;
  const { plan, program } = PLAN_PROGRAM[name];
  const words = accountWords(name, programs?.[name].account);
  const chosen = shown.subscription?.name === name && shown.subscription.sign_in !== "atlas";
  return (
    <Row
      title={`Use my ${plan} subscription`}
      sub={
        words
          ? `${capital(words)}, the account ${program} on ${computer} is signed in to. No key needed.`
          : `Atlas runs on ${plans}, through ${program} on ${computer}. No key needed.`
      }
    >
      <Button type="submit" size="sm" variant="primary" disabled={busy || offline}>
        {busy ? `Checking ${program}…` : chosen ? "Check again" : "Use it"}
      </Button>
    </Row>
  );
}

/** The user's Claude subscription: Use it checks their own Claude Code is signed in to a Claude
 * plan before their chats run on it; An account for Atlas alone signs Claude Code in to another; a
 * token from `claude setup-token` signs it in on a server, masked, emptied as it goes and never
 * shown again. */
function ClaudeForm({ shown }: { shown: ModelKeyView }) {
  const [token, setToken] = useState("");
  const { busy, problem, setProblem, choose } = useSubscription("claude");
  const withToken = shown.subscription?.name === "claude" && shown.subscription.sign_in === "token";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const sent = token.trim();
    setToken("");
    // Check again keeps a token pasted before; Use it runs on Claude Code's own sign-in.
    void choose(sent ? { token: sent } : withToken ? {} : { sign_in: "program" });
  };
  return (
    <form aria-label="Your Claude subscription" autoComplete="off" onSubmit={submit}>
      <Group title="Claude subscription">
        <ul className={ROWS}>
          <ProgramRow name="claude" shown={shown} busy={busy} plans="your Claude Pro or Max plan" />
          <ForAtlasRow
            name="claude"
            shown={shown}
            busy={busy}
            onUse={(signIn) => choose({ sign_in: signIn })}
            onProblem={setProblem}
          />
          <Row
            title="Sign-in token"
            sub={
              <>
                Only on a server: run <code className="font-mono">claude setup-token</code> there
                and paste its token.
              </>
            }
          >
            <input
              aria-label="Sign-in token"
              className={FIELD}
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={token}
              disabled={busy}
              placeholder={withToken ? "Paste a new token to replace it" : ""}
              onChange={(event) => setToken(event.target.value)}
            />
          </Row>
        </ul>
        {problem && (
          <p role="alert" className="m-0 px-1 text-meta text-ink-2">
            <Commands words={problem} />
          </p>
        )}
      </Group>
    </form>
  );
}

function ChatGptForm({ shown }: { shown: ModelKeyView }) {
  const { busy, problem, setProblem, choose } = useSubscription("chatgpt");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void choose({ sign_in: "program" });
  };
  return (
    <form aria-label="Your ChatGPT subscription" onSubmit={submit}>
      <Group title="ChatGPT subscription">
        <ul className={ROWS}>
          <ProgramRow name="chatgpt" shown={shown} busy={busy} plans="your ChatGPT plan" />
          <ForAtlasRow
            name="chatgpt"
            shown={shown}
            busy={busy}
            onUse={(signIn) => choose({ sign_in: signIn })}
            onProblem={setProblem}
          />
        </ul>
        {problem && (
          <p role="alert" className="m-0 px-1 text-meta text-ink-2">
            <Commands words={problem} />
          </p>
        )}
      </Group>
    </form>
  );
}

export function Commands({ words }: { words: string }) {
  return words
    .split("`")
    .map((part, index) => (
      <Fragment key={`${index}:${part}`}>
        {index % 2 === 1 ? <code className="font-mono">{part}</code> : part}
      </Fragment>
    ));
}

export function KeyForm({
  shown,
  provider,
}: {
  shown: ModelKeyView;
  provider?: ModelProviderName;
}) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const queries = useQueryClient();
  const offline = useOffline();
  const first =
    shown.providers.find((each) => each.name === (provider ?? shown.provider)) ??
    shown.providers[0];
  const [name, setName] = useState<ModelProviderName | undefined>(first?.name);
  const chosen: ModelProviderView | undefined = shown.providers.find((each) => each.name === name);
  const [model, setModel] = useState<ChosenModel>({
    from: "choice",
    name: shown.provider === name && shown.model ? shown.model : (chosen?.models[0] ?? ""),
  });
  const [address, setAddress] = useState(
    shown.provider === MODEL_SERVER && shown.address ? typedAddress(shown.address) : "",
  );
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // The model list is asked again a moment after the key or the address stops changing, so each
  // keystroke doesn't reach the provider.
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
  const detected = useQuery({
    ...localServersQuery(engine),
    enabled: server && shown.plan === null,
  });
  const localServers = detected.data?.servers ?? [];
  const list = useQuery({
    ...modelListQuery({ engine, provider: chosen?.name ?? "openai", asked, server }),
    enabled: chosen !== undefined && (!server || asked.address !== ""),
  });
  if (!chosen) return null;
  // An empty key box keeps the key saved for this provider (a server's only at its address), so
  // changing the model alone needs no key pasted again; the engine checks it again.
  const keepsKey =
    shown.provider === chosen.name &&
    (!server || address.trim() === typedAddress(shown.address ?? "")) &&
    !key.trim();
  // A key is typed for one provider: choosing another empties it, and its list is read with no
  // key typed, so the key never goes to another provider.
  const pick = (picked: string) => {
    const next = shown.providers.find((each) => each.name === picked);
    if (!next) return;
    setName(next.name);
    setModel({
      from: "choice",
      name: shown.provider === next.name && shown.model ? shown.model : (next.models[0] ?? ""),
    });
    setKey("");
    settle.cancel();
    ask({ key: "", address });
    setProblem(null);
  };
  const submit = async (keepSubscription: boolean) => {
    setBusy(true);
    setProblem(null);
    const asked: ModelKeySaveParams = {
      provider: chosen.name,
      model: model.name.trim(),
      key: keepsKey ? null : key,
      ...(keepSubscription ? { keep_subscription: true } : {}),
    };
    const saved = await attempt(
      engine.once("model_key.save", server ? { ...asked, address: address.trim() } : asked),
    );
    if (saved.ok) {
      queries.setQueryData(MODEL_KEY, saved.value);
      // Emptied once kept: the key stays only while Save may be pressed again with it.
      setKey("");
      ask({ key: "", address });
      setModel({ from: "choice", name: asked.model });
      toast(
        keepSubscription
          ? `Saved ${chosen.shown} key beside your subscription.`
          : server
            ? "Atlas now runs on your own model."
            : `Atlas now runs on your ${chosen.shown} key.`,
      );
    } else setProblem(reason(saved.error));
    setBusy(false);
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    void submit(false);
  };
  const disabled =
    busy ||
    offline ||
    !model.name.trim() ||
    (server ? !address.trim() : !keepsKey && key.trim().length < LEAST_KEY);
  return (
    <form aria-label="Your own key" autoComplete="off" onSubmit={(event) => void save(event)}>
      <Group title={shown.provider ? "Change your key" : "Your own key"} anchor="own-key">
        <ul className={ROWS}>
          <Row title="Provider">
            <select
              aria-label="Provider"
              className={FIELD}
              value={chosen.name}
              disabled={busy}
              onChange={(event) => pick(event.target.value)}
            >
              {shown.providers.map((each) => (
                <option key={each.name} value={each.name}>
                  {isModelServer(each) ? "My own model" : each.shown}
                </option>
              ))}
            </select>
          </Row>
          {server && (
            <Row
              title="Address"
              sub={
                <>
                  {`Where your model server answers: Ollama, LM Studio, llama.cpp or vLLM, on ${computer} or another on your network.`}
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
                            ? `Use ${found.name} (${found.models.length})`
                            : `Use ${found.name}`}
                        </Button>
                      ))}
                    </span>
                  )}
                </>
              }
            >
              <input
                aria-label="Address"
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
          <Row
            title="Model"
            sub={modelWords({
              chosen,
              server,
              list: list.data,
              keyed: key.trim().length >= LEAST_KEY || shown.provider === chosen.name,
            })}
          >
            <ModelChoice
              choices={choicesOf(chosen, list.data)}
              chosen={model}
              disabled={busy}
              onChoose={setModel}
            />
          </Row>
          <Row
            title={server ? "Key" : `${chosen.shown} key`}
            sub={
              server ? (
                "Only if your server asks for one."
              ) : (
                <>
                  {chosen.keys_page && `Make one at ${chosen.keys_page}`}
                  {chosen.free_tier && <span className="block">{chosen.free_tier}</span>}
                </>
              )
            }
          >
            <input
              aria-label={server ? "Key" : `${chosen.shown} key`}
              className={FIELD}
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={key}
              disabled={busy}
              placeholder={
                shown.provider === chosen.name ? "Leave empty to keep your saved key" : ""
              }
              onChange={(event) => {
                setKey(event.target.value);
                askSoon({ key: event.target.value, address });
              }}
            />
          </Row>
        </ul>
        <div className="flex flex-wrap items-center justify-end gap-3 px-1">
          {problem && (
            <p role="alert" className="m-0 mr-auto text-meta text-ink-2">
              <Commands words={problem} />
            </p>
          )}
          {busy && server && (
            <p className="m-0 mr-auto text-meta text-ink-3">
              A model on a computer without a graphics card can take a few minutes to answer.
            </p>
          )}
          {shown.subscription !== null && (
            <Button
              type="button"
              size="sm"
              variant="quiet"
              disabled={disabled}
              onClick={() => void submit(true)}
            >
              Keep subscription &amp; save
            </Button>
          )}
          <Button type="submit" size="sm" variant="primary" disabled={disabled}>
            {busy
              ? server
                ? "Checking your model server…"
                : `Checking with ${chosen.shown}…`
              : "Save"}
          </Button>
        </div>
      </Group>
    </form>
  );
}

function BackgroundModelSection({ shown }: { shown: ModelKeyView }) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const queries = useQueryClient();
  const offline = useOffline();
  const bg = shown.background ?? null;
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const bgProvider = shown.providers.find((each) => each.name === bg?.provider);
  const remove = async () => {
    setRemoving(true);
    const removed = await attempt(engine.once("model_key.remove_background", {}));
    if (removed.ok) {
      queries.setQueryData(MODEL_KEY, removed.value);
      toast("Background work now uses your main model.");
    } else toast(reason(removed.error));
    setRemoving(false);
  };
  return (
    <Group title="Background work">
      <ul className={ROWS}>
        <Row
          title={
            bg ? `${bgProvider?.shown ?? bg.provider} · ${bg.model}` : "Same as your main model"
          }
          sub={
            bg
              ? bg.refused
                ? bg.refused
                : `Routines, wake-ups, hourly rounds, and memory upkeep run on this model${bg.address ? ` at ${typedAddress(bg.address)}` : ""}. Saved ${dayOf(bg.saved_at)}.`
              : "Optional: route routines, hourly rounds, and memory upkeep to a cheaper API model or a local Ollama/LM Studio model while keeping your main model for chat."
          }
        >
          <div className="flex items-center gap-2">
            {bg && (
              <Button
                size="sm"
                variant="quiet"
                disabled={removing || offline}
                onClick={() => void remove()}
              >
                Remove
              </Button>
            )}
            <Button
              size="sm"
              variant="quiet"
              disabled={removing || offline}
              onClick={() => setEditing((open) => !open)}
            >
              {editing ? "Close" : bg ? "Change" : "Choose model"}
            </Button>
          </div>
        </Row>
      </ul>
      {editing && (
        <BackgroundKeyForm shown={shown} computer={computer} onSaved={() => setEditing(false)} />
      )}
    </Group>
  );
}

function BackgroundKeyForm({
  shown,
  computer,
  onSaved,
}: {
  shown: ModelKeyView;
  computer: string;
  onSaved: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const bg = shown.background ?? null;
  const first = shown.providers.find((each) => each.name === bg?.provider) ?? shown.providers[0];
  const [name, setName] = useState<ModelProviderName | undefined>(first?.name);
  const chosen: ModelProviderView | undefined = shown.providers.find((each) => each.name === name);
  const [model, setModel] = useState<ChosenModel>({
    from: "choice",
    name: bg?.provider === name && bg?.model ? bg.model : (chosen?.models[0] ?? ""),
  });
  const [address, setAddress] = useState(
    bg?.provider === MODEL_SERVER && bg.address ? typedAddress(bg.address) : "",
  );
  const [key, setKey] = useState("");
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
      enabled: server && shown.plan === null,
    }).data?.servers ?? [];
  const list = useQuery({
    ...modelListQuery({ engine, provider: chosen?.name ?? "openai", asked, server }),
    enabled: chosen !== undefined && (!server || asked.address !== ""),
  });
  if (!chosen) return null;
  const keepsKey =
    bg?.provider === chosen.name &&
    (!server || address.trim() === typedAddress(bg.address ?? "")) &&
    !key.trim();
  const pick = (picked: string) => {
    const next = shown.providers.find((each) => each.name === picked);
    if (!next) return;
    setName(next.name);
    setModel({
      from: "choice",
      name: bg?.provider === next.name && bg.model ? bg.model : (next.models[0] ?? ""),
    });
    setKey("");
    settle.cancel();
    ask({ key: "", address });
    setProblem(null);
  };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    const params: ModelKeySaveParams = {
      provider: chosen.name,
      model: model.name.trim(),
      key: keepsKey ? null : key,
    };
    const saved = await attempt(
      engine.once(
        "model_key.save_background",
        server ? { ...params, address: address.trim() } : params,
      ),
    );
    if (saved.ok) {
      queries.setQueryData(MODEL_KEY, saved.value);
      setKey("");
      toast(`Background work now runs on ${chosen.shown} · ${params.model}.`);
      onSaved();
    } else setProblem(reason(saved.error));
    setBusy(false);
  };
  return (
    <form
      aria-label="Background work model"
      autoComplete="off"
      className="mt-2"
      onSubmit={(event) => void save(event)}
    >
      <ul className={ROWS}>
        <Row title="Provider">
          <select
            aria-label="Background provider"
            className={FIELD}
            value={chosen.name}
            disabled={busy}
            onChange={(event) => pick(event.target.value)}
          >
            {shown.providers.map((each) => (
              <option key={each.name} value={each.name}>
                {isModelServer(each) ? "My own model" : each.shown}
              </option>
            ))}
          </select>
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
                          ? `Use ${found.name} (${found.models.length})`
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
            placeholder={bg?.provider === chosen.name ? "Leave empty to keep saved key" : ""}
            onChange={(event) => {
              setKey(event.target.value);
              askSoon({ key: event.target.value, address });
            }}
          />
        </Row>
      </ul>
      <div className="mt-2 flex flex-wrap items-center justify-end gap-3 px-1">
        {problem && (
          <p role="alert" className="m-0 mr-auto text-meta text-ink-2">
            <Commands words={problem} />
          </p>
        )}
        <Button
          type="submit"
          size="sm"
          variant="primary"
          disabled={
            busy ||
            offline ||
            !model.name.trim() ||
            (server ? !address.trim() : !keepsKey && key.trim().length < LEAST_KEY)
          }
        >
          {busy ? "Checking…" : "Save background model"}
        </Button>
      </div>
    </form>
  );
}
