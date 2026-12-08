// Settings › Language: which language model Atlas thinks with, as Speech lists what hears the user,
// on the shared provider cards. Runs on says whose AI it is now: Atlas's own, included in the Plan
// or the key this Atlas was set up with, the user's key, their own model, or their plan, and what
// that leaves to a key. Then the cards, each saying what it costs the user and where what Atlas
// sends goes, with Test: the user's Claude and ChatGPT plans, offered where no gateway names a Plan
// (the engine is the user's own), Use checking their own Claude Code or Codex is signed in
// (`model_key.use_subscription`) and Test asking each program without a turn
// (`model_key.programs`), each naming the account its program is signed in to, and Change opening
// the plan's sheet: that account, An account for Atlas alone, and Claude's token from
// `claude setup-token` on a server (`PlanSheet`); the
// providers the user brings a key to, each Set up or Change opening its sheet with the model to
// choose (`LanguageSheets`); and My own model, the user's own model server by its address. A key or
// token goes in a masked box, is checked before it is kept, and never comes back. On the own-key
// plan, no key (or a refused one) says plainly that Atlas waits for one. Remove key goes back to
// Atlas's AI (`model_key.remove`); choosing one plan leaves the other; saving a key, Use on a saved
// one, or Stop using switches the chats back from a plan (`model_key.leave_subscription`).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type {
  ModelKeyView,
  ModelProviderView,
  SubscriptionName,
} from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { MODEL_KEY, modelKeyQuery, programsQuery } from "../../api/model-key";
import { dayOf } from "../../api/plan";
import { useEngineComputer } from "../../api/self-hosted";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { BackgroundModelSection } from "./BackgroundModelSection";
import { isModelServer, typedAddress } from "./KeyForm";
import { KeyedSheet, PlanSheet, ServerSheet, useSubscription } from "./LanguageSheets";
import { accountWords, chosenAccount, PLAN_PROGRAM, useForAtlas } from "./PlanAccount";
import {
  type KeyCheck,
  ProviderCard,
  type ProviderState,
  type ProviderWhere,
  ProviderList,
} from "./provider-card";
import { SettingsFrame } from "./SettingsFrame";
import { Group, NOTE, NotReady, Row, ROWS } from "./settings-parts";

/** The sheet open over the page: a provider's key, the user's own model server, or a plan's
 * account. */
type Sheet =
  | { kind: "key"; provider: ModelProviderView }
  | { kind: "server" }
  | { kind: "plan"; name: SubscriptionName };

export function LanguageTab() {
  const engine = useEngine();
  const read = useQuery(modelKeyQuery(engine));
  const shown = read.data;
  const [sheet, setSheet] = useState<Sheet | null>(null);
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
            <Group title="Your plan" anchor="plan">
              <ProviderList label="Your plan">
                <PlanCard
                  shown={shown}
                  name="claude"
                  onChange={() => setSheet({ kind: "plan", name: "claude" })}
                />
                <PlanCard
                  shown={shown}
                  name="chatgpt"
                  onChange={() => setSheet({ kind: "plan", name: "chatgpt" })}
                />
              </ProviderList>
              <p className={NOTE}>
                Atlas's work on your Claude or ChatGPT subscription counts toward that plan's usage
                limits, as Claude Code's and Codex's own does.
              </p>
            </Group>
          )}
          <Group title="Your key" anchor="own-key">
            <ProviderList label="Your key">
              {shown.providers
                .filter((each) => !isModelServer(each))
                .map((each) => (
                  <KeyedCard
                    key={each.name}
                    shown={shown}
                    provider={each}
                    onOpen={() => setSheet({ kind: "key", provider: each })}
                  />
                ))}
            </ProviderList>
          </Group>
          {shown.providers.some(isModelServer) && (
            <Group title="My own model" anchor="own-model">
              <ProviderList label="My own model">
                <ServerCard shown={shown} onOpen={() => setSheet({ kind: "server" })} />
              </ProviderList>
            </Group>
          )}
          <p className={NOTE}>
            Atlas checks the key with its provider, or tries your own model, before keeping it. A
            provider bills you for what Atlas uses; your own model costs nothing. The key is kept
            sealed and never shown again.
          </p>
          <BackgroundModelSection shown={shown} />
          <UsageSection />
          {sheet?.kind === "key" && (
            <KeyedSheet shown={shown} chosen={sheet.provider} onClose={() => setSheet(null)} />
          )}
          {sheet?.kind === "server" && <ServerSheet shown={shown} onClose={() => setSheet(null)} />}
          {sheet?.kind === "plan" && (
            <PlanSheet shown={shown} name={sheet.name} onClose={() => setSheet(null)} />
          )}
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

/** Calls that switch what Atlas runs on and put the engine's answer on the page, saying why when
 * one is refused. */
function useSwitch() {
  const engine = useEngine();
  const queries = useQueryClient();
  return {
    engine,
    /** Resolves with the engine's refusal in its words; null once it switched. */
    run: async (call: Promise<ModelKeyView | AlreadyDone>): Promise<string | null> => {
      const done = await attempt(call);
      if (!done.ok) return reason(done.error);
      if (done.value instanceof AlreadyDone)
        void queries.invalidateQueries({ queryKey: MODEL_KEY });
      else queries.setQueryData(MODEL_KEY, done.value);
      return null;
    },
  };
}

/** A key provider's card: Set up with no key saved for it, In use while Atlas runs on it, and
 * Use to go back to it from a plan. A refused key says so under the card. */
function KeyedCard({
  shown,
  provider,
  onOpen,
}: {
  shown: ModelKeyView;
  provider: ModelProviderView;
  onOpen: () => void;
}) {
  const offline = useOffline();
  const { engine, run } = useSwitch();
  const [busy, setBusy] = useState(false);
  const saved = shown.provider === provider.name;
  const state = savedState(shown, saved);
  const act = async (call: Promise<ModelKeyView | AlreadyDone>) => {
    setBusy(true);
    const refused = await run(call);
    if (refused) toast(refused);
    setBusy(false);
  };
  return (
    <ProviderCard
      name={provider.shown}
      detail={saved && shown.model ? shown.model : (provider.models[0] ?? "")}
      cost="your-key"
      where={{ kind: "sent", to: provider.shown }}
      state={state}
      busy={busy || offline}
      problem={saved && shown.refused ? shown.refused : undefined}
      onSetup={onOpen}
      onChange={state.kind === "setup" ? undefined : onOpen}
      onUse={() => void act(engine.once("model_key.leave_subscription", {}))}
      onTest={() => engine.request("model_key.test", { provider: provider.name })}
      onRemove={() => void act(engine.once("model_key.remove", {}))}
    />
  );
}

/** The user's own model server's card: on this computer or on another, by the address saved. */
function ServerCard({ shown, onOpen }: { shown: ModelKeyView; onOpen: () => void }) {
  const offline = useOffline();
  const { engine, run } = useSwitch();
  const [busy, setBusy] = useState(false);
  const saved = shown.provider === "model-server";
  const address = saved && shown.address ? typedAddress(shown.address) : null;
  const state = savedState(shown, saved);
  return (
    <ProviderCard
      name="My own model"
      detail={
        address && shown.model
          ? `${shown.model} at ${address}`
          : "Ollama, LM Studio, llama.cpp or vLLM"
      }
      cost="free"
      where={whereServer(address)}
      state={state}
      busy={busy || offline}
      onSetup={onOpen}
      onChange={state.kind === "setup" ? undefined : onOpen}
      onUse={() => {
        setBusy(true);
        void run(engine.once("model_key.leave_subscription", {})).then((refused) => {
          if (refused) toast(refused);
          setBusy(false);
        });
      }}
      onTest={() => engine.request("model_key.test", { provider: "model-server" })}
    />
  );
}

/** A saved key's card is in use while Atlas runs on it (a refused one too, on the own-key plan,
 * which waits for a new one); ready while a plan runs instead; else it is set up. */
function savedState(shown: ModelKeyView, saved: boolean): ProviderState {
  if (!saved) return { kind: "setup" };
  if (shown.use === "own-key" || shown.use === "key-refused") return { kind: "chosen" };
  return shown.refused ? { kind: "setup" } : { kind: "ready" };
}

/** Where what Atlas sends its own model goes: nowhere but this computer for a server on its own
 * address, else to the computer the address names. */
function whereServer(address: string | null): ProviderWhere {
  if (address === null) return { kind: "this-computer" };
  const host = URL.canParse(address) ? new URL(address).hostname.replace(/^\[|\]$/g, "") : "";
  return host === "localhost" || host === "::1" || host.startsWith("127.")
    ? { kind: "this-computer" }
    : { kind: "sent", to: host || "your model server" };
}

const PLAN_CARD = {
  claude: {
    to: "Anthropic",
    detail: (computer: string) => `Pro or Max, through Claude Code on ${computer}`,
  },
  chatgpt: {
    to: "OpenAI",
    detail: (computer: string) => `Through Codex on ${computer}`,
  },
} as const satisfies Record<SubscriptionName, unknown>;

/** A plan the user already pays for, named by the account its program is signed in to: Use checks
 * the program is signed in and runs Atlas on it, saying plainly under the card what's missing; Test
 * asks the program without a turn; Change opens the plan's sheet, for Claude always (its token),
 * for ChatGPT where An account for Atlas alone can be offered. */
function PlanCard({
  shown,
  name,
  onChange,
}: {
  shown: ModelKeyView;
  name: SubscriptionName;
  onChange: () => void;
}) {
  const offline = useOffline();
  const computer = useEngineComputer();
  const engine = useEngine();
  const queries = useQueryClient();
  const programs = useQuery(programsQuery(engine)).data;
  const forAtlas = useForAtlas();
  const choose = useSubscription(name);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { plan, program } = PLAN_PROGRAM[name];
  const chosen = shown.subscription?.name === name;
  const account = chosen
    ? chosenAccount(shown, programs)
    : accountWords(name, programs?.[name].account);
  const use = async () => {
    setBusy(true);
    setProblem(null);
    setProblem(await choose({ sign_in: "program" }));
    setBusy(false);
  };
  const test = async (): Promise<KeyCheck> => {
    const found = (await queries.fetchQuery({ ...programsQuery(engine), staleTime: 0 }))[name];
    switch (found.state) {
      case "signed-in":
        return { works: true, said: `${program} is signed in to your plan on ${computer}.` };
      case "signed-out":
        return {
          works: false,
          said: `${program} is on ${computer} but not signed in to your plan. Run \`${found.sign_in}\` there.`,
        };
      case "missing":
        return {
          works: false,
          said: `${program} isn't on ${computer}. Install it with \`${found.install}\`.`,
        };
      default: {
        const _exhaustive: never = found.state;
        return _exhaustive;
      }
    }
  };
  return (
    <ProviderCard
      name={plan}
      detail={
        account ? `${account}, through ${program} on ${computer}` : PLAN_CARD[name].detail(computer)
      }
      cost="your-plan"
      where={{ kind: "sent", to: PLAN_CARD[name].to }}
      state={{ kind: chosen ? "chosen" : "ready" }}
      busy={busy || offline}
      problem={problem ?? undefined}
      onUse={() => void use()}
      onTest={test}
      onChange={name === "claude" || forAtlas ? onChange : undefined}
    />
  );
}

/** The one row saying whose key calls go out on now, with Remove key once a key is saved. */
function UseRow({ shown }: { shown: ModelKeyView }) {
  const computer = useEngineComputer();
  const offline = useOffline();
  const { engine, run } = useSwitch();
  const programs = useQuery({
    ...programsQuery(engine),
    enabled: shown.subscription !== null,
  }).data;
  const [busy, setBusy] = useState(false);
  const provider = shown.providers.find((each) => each.name === shown.provider);
  const yours = provider && shown.model ? `${provider.shown} · ${shown.model}` : "";
  const act = async (call: Promise<ModelKeyView | AlreadyDone>) => {
    setBusy(true);
    const refused = await run(call);
    if (refused) toast(refused);
    setBusy(false);
  };
  const server = provider !== undefined && isModelServer(provider);
  const removeButton = shown.provider && (
    <Button
      size="sm"
      variant="quiet"
      disabled={busy || offline}
      onClick={() => void act(engine.once("model_key.remove", {}))}
    >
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
              onClick={() => void act(engine.once("model_key.leave_subscription", {}))}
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
