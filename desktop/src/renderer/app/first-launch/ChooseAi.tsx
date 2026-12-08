// Which AI should Atlas use? (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md):
// onboarding's first screen on a Self-hosted Atlas that has no AI yet (`needs-key`). The user's
// Claude plan or ChatGPT plan, each row saying whether its program (Claude Code, Codex) is on this
// computer and signed in, an AI key, or the user's own model on a server they run (Settings ›
// Model's key form opened on My own model): Settings › Language's own methods, so the choice is the
// same one (`model_key.use_subscription`, `model_key.save`), and onboarding goes on once the engine
// says Atlas has an AI. A plan whose program is missing or signed out is set up first
// (`PlanSetUp`): Atlas installs the program and opens its own sign-in in the browser. With Atlas on
// another computer, the rows say what its engine finds there (`model_key.programs`) and Set it up
// shows the commands to run there (`PlanSetUpThere`,
// docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md). A signed-in plan
// names the account, as its program tells the engine, and on this computer Use a different account
// signs the program in to another for Atlas alone, in Atlas's own folder, so the program in the
// user's terminal stays signed in as it was
// (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type {
  ModelKeyProgramsView,
  ModelKeyView,
  ModelProviderName,
} from "../../../contract/generated";
import type { PlanName, PlanProgram, SignInFolder } from "../../../shared/self-hosting";
import { reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { localServersQuery, MODEL_KEY, PROGRAMS, programsQuery } from "../../api/model-key";
import { useEngineComputer, useEngineHere } from "../../api/self-hosted";
import { planKey, planQuery, selfHosting } from "../../api/self-hosting";
import { Icon } from "../../components/icon";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { bringIntoView } from "../../lib/scroll-into-view";
import { accountWords, Commands, capital, isModelServer, KeyForm } from "../settings";
import { ChoiceRow } from "./ChoiceRow";
import { PLAN_WORDS, PlanSetUp, type Stage } from "./PlanSetUp";
import { PlanSetUpThere } from "./PlanSetUpThere";

export function ChooseAi({ model }: { model: ModelKeyView }) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const queries = useQueryClient();
  const here = useEngineHere();
  const programs = useQuery({ ...programsQuery(engine), enabled: here !== undefined });
  const localServers =
    useQuery({
      ...localServersQuery(engine),
      enabled: model.plan === null,
    }).data?.servers ?? [];
  // The plan being set up, and the folder its program signs in to: its own, or Atlas's.
  const [setting, setSetting] = useState<{
    name: PlanName;
    stage: Stage;
    folder: SignInFolder;
  } | null>(null);
  // The plan being set up on the other computer Atlas runs on.
  const [there, setThere] = useState<PlanName | null>(null);
  // The key form, once a row's button opens it: on the first provider, or on My own model.
  const [form, setForm] = useState<KeyFormOn | null>(null);
  const [using, setUsing] = useState<PlanName | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const currentSetUp = useRef(0);
  const opening = useRef(false);
  const open = (on: KeyFormOn) => {
    opening.current = form !== on;
    setForm(on);
  };

  /** Runs the plan's subscription in Atlas: the engine checks the program again, signed in with
   * Claude's pasted `token` when there is one, else in the folder named, and keeps the choice, and
   * onboarding goes on once it says Atlas has an AI. */
  const use = async (name: PlanName, how: { token?: string; sign_in?: SignInFolder }) => {
    setUsing(name);
    setProblem(null);
    const used = await attempt(engine.once("model_key.use_subscription", { name, ...how }));
    if (used.ok) queries.setQueryData(MODEL_KEY, used.value);
    else setProblem(reason(used.error));
    setUsing(null);
  };

  const setUp = async (name: PlanName, from: PlanProgram, folder: SignInFolder = "program") => {
    const mine = ++currentSetUp.current;
    const stillCurrent = () => currentSetUp.current === mine;
    const show = (stage: Stage) => {
      if (stillCurrent()) setSetting({ name, stage, folder });
    };
    const bridge = selfHosting();
    if (from === "missing") {
      show("installing");
      const installed = await attempt(bridge.installPlan(name));
      if (!stillCurrent()) return;
      if (!installed.ok || installed.value !== "done") return show("install-failed");
    }
    show("signing-in");
    const signed = await attempt(bridge.signInPlan(name, folder));
    if (signed.ok && signed.value === "cancelled") return;
    if (folder === "atlas") {
      if (!signed.ok || signed.value !== "done") return show("sign-in-failed");
      const now = await attempt(queries.fetchQuery({ ...programsQuery(engine), staleTime: 0 }));
      return show(now.ok && now.value[name].atlas ? "ready" : "sign-in-failed");
    }
    void queries.invalidateQueries({ queryKey: PROGRAMS });
    const now = await attempt(bridge.plan(name));
    if (now.ok) queries.setQueryData(planKey(name), now.value);
    show(now.ok && now.value === "signed-in" ? "ready" : "sign-in-failed");
  };

  const back = () => {
    if (setting) void attempt(selfHosting().cancelPlanSignIn(setting.name));
    currentSetUp.current += 1;
    setSetting(null);
    setProblem(null);
    void queries.invalidateQueries({ queryKey: ["self-hosting", "plan"] });
    void queries.invalidateQueries({ queryKey: PROGRAMS });
  };

  if (there)
    return (
      <PlanSetUpThere
        name={there}
        computer={computer}
        program={programs.data?.[there]}
        checking={programs.isFetching}
        using={using === there}
        problem={problem}
        onBack={() => {
          setThere(null);
          setProblem(null);
          void programs.refetch();
        }}
        onCheckAgain={() => void programs.refetch()}
        onUse={(token) => void use(there, token ? { token } : {})}
      />
    );

  if (setting)
    return (
      <PlanSetUp
        name={setting.name}
        stage={setting.stage}
        folder={setting.folder}
        account={signedInAs(setting.name, setting.folder, programs.data)}
        using={using === setting.name}
        problem={problem}
        onBack={back}
        onTryAgain={(from) => void setUp(setting.name, from, setting.folder)}
        onUse={() => void use(setting.name, { sign_in: setting.folder })}
      />
    );

  return (
    <TakeoverFrame center>
      <div className="flex flex-col items-center gap-2">
        <h1 className="m-0 font-display text-page font-normal">Which AI should Atlas use?</h1>
        <p className="m-0 max-w-[58ch] text-body text-ink-2">
          Use a plan you already pay for, and Atlas costs you nothing more. Its use counts toward
          that plan&apos;s limits.
        </p>
      </div>
      <ul
        aria-label="Which AI"
        className="m-0 flex w-full max-w-[560px] list-none flex-col gap-2.5 p-0"
      >
        {(["claude", "chatgpt"] as const).map((name) => (
          <PlanRow
            key={name}
            name={name}
            using={using === name}
            onUse={() => void use(name, { sign_in: "program" })}
            onSetUp={(found) => {
              setProblem(null);
              if (found.at === "here") void setUp(name, found.program);
              else setThere(name);
            }}
            onOtherAccount={() => {
              setProblem(null);
              void setUp(name, "signed-out", "atlas");
            }}
          />
        ))}
        <ChoiceRow mark={<Icon name="key" size="s" />} title="An AI key" says={keyWords(model)}>
          <Button variant="quiet" onClick={() => open("key")}>
            Add a key
          </Button>
        </ChoiceRow>
        <ChoiceRow
          mark={<Icon name="computer" size="s" />}
          title="My own model"
          says={
            localServers.length > 0
              ? `Found ${localServers.map((s) => (s.models.length > 0 ? `${s.name} (${s.models[0]})` : s.name)).join(" and ")} running on ${computer}. Free, private, no API key needed.`
              : `A model you run with Ollama, LM Studio, llama.cpp or vLLM, on ${computer} or another on your network. Free, but slow without a graphics card.`
          }
        >
          <Button variant="quiet" onClick={() => open("model-server")}>
            Set it up
          </Button>
        </ChoiceRow>
      </ul>
      {problem && (
        <p role="alert" className="m-0 max-w-[58ch] text-meta text-ink-2">
          <Commands words={problem} />
        </p>
      )}
      {form && (
        <div
          key={form}
          ref={(box) => {
            if (!box || !opening.current) return;
            opening.current = false;
            bringIntoView(box, { smooth: true });
            box.querySelector<HTMLElement>("select, input")?.focus({ preventScroll: true });
          }}
          className="w-full max-w-[560px] text-left"
        >
          <KeyForm shown={model} provider={form === "key" ? undefined : form} />
        </div>
      )}
      <p className="m-0 text-faint text-ink-3">You can switch any time in Settings › Language.</p>
    </TakeoverFrame>
  );
}

type KeyFormOn = "key" | Extract<ModelProviderName, "model-server">;

const PROVIDERS = new Intl.ListFormat("en-GB", { type: "disjunction" });

function keyWords(model: ModelKeyView): string {
  const keyed = model.providers.filter((each) => !isModelServer(each));
  const names = PROVIDERS.format(keyed.map((each) => each.shown));
  const free = keyed.filter((each) => each.free_tier).map((each) => each.shown);
  const nothing = free.length
    ? `, or nothing within ${PROVIDERS.format(free.map((each) => `${each}'s`))} free allowance`
    : "";
  return `${names}. You pay that provider for what Atlas uses${nothing}.`;
}

/** The account a sign-in landed on, for its step once it is done: the program's own, or the one
 * for Atlas alone. */
function signedInAs(
  name: PlanName,
  folder: SignInFolder,
  programs: ModelKeyProgramsView | undefined,
): string | null {
  const words = accountWords(name, programs?.[name][folder === "atlas" ? "atlas" : "account"]);
  return words && capital(words);
}

/** A plan's program on the computer Atlas runs on: this one (`here`), as main finds it, or another
 * (`there`), as its engine says. */
interface Found {
  at: "here" | "there";
  program: PlanProgram;
}

/** What a plan's program says on its row, on `computer` the engine runs on: this one, where Atlas
 * installs it, or another, where the user does; still looking until both are known. Signed in, the
 * account it is signed in to, once the engine says it. */
function programSays(
  name: PlanName,
  found: Found | undefined,
  computer: string,
  account: string | null,
): string {
  const { program: app } = PLAN_WORDS[name];
  if (!found) return `Looking for ${app} on ${computer}…`;
  switch (found.program) {
    case "signed-in":
      return account
        ? `${capital(account)}, through ${app} on ${computer}.`
        : `${app} is signed in on ${computer}.`;
    case "signed-out":
      return `${app} is on ${computer} but not signed in to your plan.`;
    case "missing":
      return found.at === "here"
        ? `${app} isn't on ${computer} yet. Atlas installs it for you.`
        : `${app} isn't on ${computer} yet. Set it up to see how to install it there.`;
    default: {
      const _exhaustive: never = found.program;
      return _exhaustive;
    }
  }
}

function PlanRow({
  name,
  using,
  onUse,
  onSetUp,
  onOtherAccount,
}: {
  name: PlanName;
  using: boolean;
  onUse: () => void;
  onSetUp: (found: Found) => void;
  /** Signs the program in to another account for Atlas alone: on this computer only. */
  onOtherAccount: () => void;
}) {
  const engine = useEngine();
  const here = useEngineHere();
  const onThis = useQuery({ ...planQuery(name), enabled: here === true }).data;
  const programs = useQuery({ ...programsQuery(engine), enabled: here !== undefined }).data;
  const there = programs?.[name].state;
  const at = here === undefined ? undefined : here ? "here" : "there";
  const program = at === "here" ? onThis : at === "there" ? there : undefined;
  const found: Found | undefined = at && program ? { at, program } : undefined;
  const computer = useEngineComputer();
  const words = PLAN_WORDS[name];
  return (
    <ChoiceRow
      mark={<span className="text-meta font-bold">{words.letter}</span>}
      title={`My ${words.plan} plan`}
      says={programSays(name, found, computer, accountWords(name, programs?.[name].account))}
      ready={found?.program === "signed-in"}
    >
      {found?.program === "signed-in" ? (
        <span className="flex flex-none flex-col items-end gap-1">
          <Button variant="primary" disabled={using} onClick={onUse}>
            {using ? `Checking ${words.program}…` : "Use it"}
          </Button>
          {found.at === "here" && (
            <Button variant="quiet" size="sm" disabled={using} onClick={onOtherAccount}>
              Use a different account
            </Button>
          )}
        </span>
      ) : (
        <Button variant="quiet" disabled={!found} onClick={() => found && onSetUp(found)}>
          Set it up
        </Button>
      )}
    </ChoiceRow>
  );
}
