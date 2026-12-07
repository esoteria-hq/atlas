// Settings › Language's sheets. A provider's and the user's own model server's are the shared key
// sheet with the page's own fields: a provider's, with the model to choose from those it serves the key typed or saved (`ModelChoice`), its free
// tier said beside the key, and Test for a key before it is saved; the user's own model server's,
// its address first and a key only if it asks for one, the key kept for another model only at the
// same address; and a plan's, the account its program is signed in to, An account for Atlas alone
// (`PlanAccount`), and Claude's sign-in token from `claude setup-token`, for a server where nobody
// can run `claude`. Save and Use it check with the engine before anything is kept
// (`model_key.save`, `model_key.use_subscription`) and switch Atlas to it; a refusal stays in the
// sheet in the engine's words.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type {
  ModelKeySaveParams,
  ModelKeyView,
  ModelProviderView,
  SignInFolder,
  SubscriptionName,
} from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import {
  localServersQuery,
  MODEL_KEY,
  type ModelsAsked,
  modelListQuery,
  PROGRAMS,
  programsQuery,
} from "../../api/model-key";
import { useEngineComputer } from "../../api/self-hosted";
import { Drawer, DrawerField } from "../../components/drawer";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useTimer } from "../../lib/timers";
import { useOffline } from "../../store/reach";
import { LEAST_KEY, typedAddress } from "./KeyForm";
import { type ChosenModel, choicesOf, ModelChoice, modelWords } from "./ModelChoice";
import { accountWords, capital, ForAtlasRow, PLAN_PROGRAM } from "./PlanAccount";
import { KeySheet } from "./key-sheet";
import type { KeyCheck } from "./provider-card";
import { Commands, FIELD, Row, ROWS } from "./settings-parts";

/** Keeps what the user typed with the engine: the page shows its answer, and a refusal comes back
 * in its words for the sheet to say. */
function useKeep() {
  const engine = useEngine();
  const queries = useQueryClient();
  return {
    engine,
    keep: async (call: Promise<ModelKeyView | AlreadyDone>, said: string): Promise<KeyCheck> => {
      const kept = await attempt(call);
      if (!kept.ok) return { works: false, said: reason(kept.error) };
      if (kept.value instanceof AlreadyDone)
        void queries.invalidateQueries({ queryKey: MODEL_KEY });
      else queries.setQueryData(MODEL_KEY, kept.value);
      return { works: true, said };
    },
    /** Removes the saved key or server; rejects when the engine refuses, for the sheet to say. */
    remove: async (): Promise<void> => {
      const removed = await engine.once("model_key.remove", {});
      if (removed instanceof AlreadyDone) void queries.invalidateQueries({ queryKey: MODEL_KEY });
      else queries.setQueryData(MODEL_KEY, removed);
    },
  };
}

/** The models to choose from, asked again a moment after the key or address typed stops changing,
 * so each keystroke doesn't reach the provider. */
function useModels(provider: ModelProviderView, server: boolean, address: string) {
  const engine = useEngine();
  const [asked, setAsked] = useState<ModelsAsked>({ key: "", address, asked: 0 });
  const settle = useTimer();
  const list = useQuery(modelListQuery({ engine, provider: provider.name, asked, server }));
  const ask = (next: { key: string; address: string }) =>
    setAsked((before) => ({
      key: next.key.trim().length >= LEAST_KEY ? next.key.trim() : "",
      address: next.address.trim(),
      asked: before.asked + 1,
    }));
  const askSoon = (next: { key: string; address: string }) => settle.start(600, () => ask(next));
  const askNow = (next: { key: string; address: string }) => {
    settle.cancel();
    ask(next);
  };
  return { list: list.data, askSoon, askNow };
}

function ModelField({
  provider,
  server,
  list,
  keyed,
  chosen,
  onChoose,
}: {
  provider: ModelProviderView;
  server: boolean;
  list: ReturnType<typeof useModels>["list"];
  keyed: boolean;
  chosen: ChosenModel;
  onChoose: (chosen: ChosenModel) => void;
}) {
  return (
    <div className="flex flex-col items-start gap-1.5">
      <span className="label">Model</span>
      <ModelChoice
        choices={choicesOf(provider, list)}
        chosen={chosen}
        disabled={false}
        onChoose={onChoose}
      />
      <span className="text-faint text-ink-3">
        {modelWords({ chosen: provider, server, list, keyed })}
      </span>
    </div>
  );
}

/** A provider the user brings a key to: its model and key. An empty key box keeps the key saved
 * for it, so changing the model alone needs no key pasted again; the engine checks it again. */
export function KeyedSheet({
  shown,
  chosen,
  onClose,
}: {
  shown: ModelKeyView;
  chosen: ModelProviderView;
  onClose: () => void;
}) {
  const { engine, keep, remove } = useKeep();
  const saved = shown.provider === chosen.name;
  const [model, setModel] = useState<ChosenModel>({
    from: "choice",
    name: saved && shown.model ? shown.model : (chosen.models[0] ?? ""),
  });
  const [typed, setTyped] = useState("");
  const [keeping, setKeeping] = useState(false);
  const [companionProblem, setCompanionProblem] = useState<string | null>(null);
  const offline = useOffline();
  const { list, askSoon } = useModels(chosen, false, "");
  const canKeepBeside =
    !keeping &&
    !offline &&
    model.name.trim() !== "" &&
    (saved || typed.trim().length >= LEAST_KEY);
  const keepBeside = async () => {
    setKeeping(true);
    setCompanionProblem(null);
    const result = await keep(
      engine.once("model_key.save", {
        provider: chosen.name,
        model: model.name.trim(),
        key: typed.trim() || null,
        keep_subscription: true,
      }),
      `Saved ${chosen.shown} key beside your subscription.`,
    );
    setKeeping(false);
    if (result.works) {
      toast(result.said);
      onClose();
    } else setCompanionProblem(result.said);
  };
  return (
    <KeySheet
      provider={chosen.shown}
      does={`Atlas thinks with ${chosen.shown}'s model on your key, and ${chosen.shown} bills your account for what it uses.`}
      keysAt={chosen.keys_page ?? undefined}
      note={`${chosen.free_tier ? `${chosen.free_tier} ` : ""}Atlas checks the key and tries the model before keeping them, keeps the key sealed and never shows it again.`}
      saved={saved}
      keyOptional={saved}
      ready={model.name.trim() !== ""}
      testsTyped
      onKeyChange={(key) => {
        setTyped(key);
        askSoon({ key, address: "" });
      }}
      onSave={(key) => {
        const asked: ModelKeySaveParams = {
          provider: chosen.name,
          model: model.name.trim(),
          key: key || null,
        };
        return keep(
          engine.once("model_key.save", asked),
          `Atlas now runs on your ${chosen.shown} key.`,
        );
      }}
      onTest={(key) =>
        engine.request("model_key.test", { provider: chosen.name, key: key || null })
      }
      onRemove={remove}
      onClose={onClose}
    >
      <ModelField
        provider={chosen}
        server={false}
        list={list}
        keyed={typed.trim().length >= LEAST_KEY || saved}
        chosen={model}
        onChoose={setModel}
      />
      {shown.subscription !== null && (
        <div className="flex flex-col items-start gap-1.5">
          <Button
            type="button"
            size="sm"
            variant="quiet"
            disabled={!canKeepBeside}
            onClick={() => void keepBeside()}
          >
            {keeping ? `Checking with ${chosen.shown}…` : "Keep subscription & save"}
          </Button>
          {companionProblem && (
            <p role="alert" className="m-0 text-meta text-ink-2">
              <Commands words={companionProblem} />
            </p>
          )}
        </div>
      )}
    </KeySheet>
  );
}

/** The user's own model server: its address, the model, and a key only if it asks for one. A saved
 * key goes again only to the address it was saved for. */
export function ServerSheet({ shown, onClose }: { shown: ModelKeyView; onClose: () => void }) {
  const { engine, keep, remove } = useKeep();
  const computer = useEngineComputer();
  const server = shown.providers.find((each) => each.name === "model-server");
  const saved = shown.provider === "model-server";
  const savedAt = saved && shown.address ? typedAddress(shown.address) : "";
  const [address, setAddress] = useState(savedAt);
  const [typed, setTyped] = useState("");
  const [keeping, setKeeping] = useState(false);
  const [companionProblem, setCompanionProblem] = useState<string | null>(null);
  const offline = useOffline();
  const [model, setModel] = useState<ChosenModel>({
    from: "choice",
    name: saved && shown.model ? shown.model : (server?.models[0] ?? ""),
  });
  const detected = useQuery({
    ...localServersQuery(engine),
    enabled: shown.plan === null,
  });
  const localServers = detected.data?.servers ?? [];
  const { list, askSoon, askNow } = useModels(
    server ?? { name: "model-server", shown: "", models: [], keys_page: null, free_tier: null },
    true,
    address,
  );
  if (!server) return null;
  const canKeepBeside = !keeping && !offline && address.trim() !== "" && model.name.trim() !== "";
  const keepBeside = async () => {
    setKeeping(true);
    setCompanionProblem(null);
    const keepsKey = saved && address.trim() === savedAt && !typed.trim();
    const result = await keep(
      engine.once("model_key.save", {
        provider: "model-server",
        model: model.name.trim(),
        key: keepsKey ? null : typed.trim(),
        address: address.trim(),
        keep_subscription: true,
      }),
      `Saved ${server.shown} key beside your subscription.`,
    );
    setKeeping(false);
    if (result.works) {
      toast(result.said);
      onClose();
    } else setCompanionProblem(result.said);
  };
  return (
    <KeySheet
      provider="Your model server"
      title="My own model"
      keyLabel="Key"
      does={`Atlas thinks with a model you run with Ollama, LM Studio, llama.cpp or vLLM, on ${computer} or another on your network. It costs nothing. A model on a computer without a graphics card can take a few minutes to answer.`}
      note="Only if your server asks for one."
      saved={saved}
      keyOptional
      ready={address.trim() !== "" && model.name.trim() !== ""}
      checking="Checking your model server…"
      removeLabel="Remove"
      onKeyChange={(key) => {
        setTyped(key);
        askSoon({ key, address });
      }}
      onSave={(key) => {
        const keepsKey = saved && address.trim() === savedAt && !key;
        return keep(
          engine.once("model_key.save", {
            provider: "model-server",
            model: model.name.trim(),
            key: keepsKey ? null : key,
            address: address.trim(),
          }),
          "Atlas now runs on your own model.",
        );
      }}
      onTest={() => engine.request("model_key.test", { provider: "model-server" })}
      onRemove={async () => {
        await remove();
        return "Your own model is removed.";
      }}
      onClose={onClose}
    >
      <DrawerField
        alone
        label="Address"
        type="text"
        spellCheck={false}
        value={address}
        placeholder="http://localhost:11434"
        onChange={(event) => {
          setAddress(event.target.value);
          askSoon({ key: typed, address: event.target.value });
        }}
      />
      {localServers.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {localServers.map((found) => (
            <Button
              key={found.address}
              type="button"
              size="sm"
              variant="quiet"
              disabled={keeping}
              onClick={() => {
                setAddress(found.address);
                if (found.models[0]) setModel({ from: "choice", name: found.models[0] });
                askNow({ key: typed, address: found.address });
              }}
            >
              {found.models.length > 0 ? `Use ${found.name} (${found.models.length})` : `Use ${found.name}`}
            </Button>
          ))}
        </div>
      )}
      <ModelField
        provider={server}
        server
        list={list}
        keyed={false}
        chosen={model}
        onChoose={setModel}
      />
      {shown.subscription !== null && (
        <div className="flex flex-col items-start gap-1.5">
          <Button
            type="button"
            size="sm"
            variant="quiet"
            disabled={!canKeepBeside}
            onClick={() => void keepBeside()}
          >
            {keeping ? "Checking your model server…" : "Keep subscription & save"}
          </Button>
          {companionProblem && (
            <p role="alert" className="m-0 text-meta text-ink-2">
              <Commands words={companionProblem} />
            </p>
          )}
        </div>
      )}
    </KeySheet>
  );
}

/** Choosing the `name` subscription: the engine checks its program is signed in where it's told
 * (`how`: a pasted token, the program's own sign-in, the one for Atlas alone, or, sent empty, as it
 * signed in before), then the chats run on it. The accounts read again, as the choice names one.
 * Resolves with the engine's refusal in its words; null once the chats run on it. */
export function useSubscription(name: SubscriptionName) {
  const engine = useEngine();
  const queries = useQueryClient();
  return async (how: { token?: string; sign_in?: SignInFolder }): Promise<string | null> => {
    const used = await attempt(engine.once("model_key.use_subscription", { name, ...how }));
    void queries.invalidateQueries({ queryKey: PROGRAMS });
    if (!used.ok) return reason(used.error);
    queries.setQueryData(MODEL_KEY, used.value);
    toast(`Atlas now runs on your ${PLAN_PROGRAM[name].plan} subscription.`);
    return null;
  };
}

/** A plan's Change: the account its program on the engine's computer is signed in to, with Use it
 * (Check again once the chats run on it); An account for Atlas alone, where the engine runs on this
 * computer; and for Claude, a token from `claude setup-token` for a server where nobody can run
 * `claude`, masked, emptied as it goes and never shown again. Once the chats run on the account
 * chosen, the sheet closes. */
export function PlanSheet({
  shown,
  name,
  onClose,
}: {
  shown: ModelKeyView;
  name: SubscriptionName;
  onClose: () => void;
}) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const offline = useOffline();
  const programs = useQuery(programsQuery(engine)).data;
  const choose = useSubscription(name);
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { plan, program } = PLAN_PROGRAM[name];
  const words = accountWords(name, programs?.[name].account);
  const withToken = shown.subscription?.name === name && shown.subscription.sign_in === "token";
  const onProgram = shown.subscription?.name === name && shown.subscription.sign_in !== "atlas";
  const pick = async (how: { token?: string; sign_in?: SignInFolder }) => {
    setBusy(true);
    setProblem(null);
    const refused = await choose(how);
    setBusy(false);
    if (refused) setProblem(refused);
    else onClose();
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const sent = token.trim();
    setToken("");
    // Check again keeps a token pasted before; Use it runs on the program's own sign-in.
    void pick(sent ? { token: sent } : withToken ? {} : { sign_in: "program" });
  };
  return (
    <Drawer title={`Your ${plan} subscription`} onClose={onClose}>
      <p className="m-0 text-body text-ink-2">
        {`Atlas runs on your ${plan} plan through ${program} on ${computer}, on the account you choose here. Its work counts toward that plan's usage limits.`}
      </p>
      <form
        aria-label={`Your ${plan} subscription`}
        autoComplete="off"
        className="flex flex-col gap-3"
        onSubmit={submit}
      >
        <ul className={ROWS}>
          <Row
            title={`Use my ${plan} subscription`}
            sub={
              words
                ? `${capital(words)}, the account ${program} on ${computer} is signed in to. No key needed.`
                : `Atlas runs on ${name === "claude" ? "your Claude Pro or Max plan" : "your ChatGPT plan"}, through ${program} on ${computer}. No key needed.`
            }
          >
            <Button type="submit" size="sm" variant="primary" disabled={busy || offline}>
              {busy ? `Checking ${program}…` : onProgram ? "Check again" : "Use it"}
            </Button>
          </Row>
          <ForAtlasRow
            name={name}
            shown={shown}
            busy={busy}
            onUse={(signIn) => pick({ sign_in: signIn })}
            onProblem={setProblem}
          />
          {name === "claude" && (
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
          )}
        </ul>
        {problem && (
          <p role="alert" className="m-0 text-meta text-ink-2">
            <Commands words={problem} />
          </p>
        )}
      </form>
    </Drawer>
  );
}
