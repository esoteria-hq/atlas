// Which AI should Atlas use? (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md):
// onboarding's first screen on a Self-hosted Atlas that has no AI yet (`needs-key`). The user's
// Claude plan or ChatGPT plan, each row saying whether its program (Claude Code, Codex) is on this
// computer and signed in, an AI key, or the user's own model on a server they run (Settings ›
// Model's key form opened on My own model): Settings › Model's own methods, so the choice is the
// same one (`model_key.use_subscription`, `model_key.save`), and onboarding goes on once the engine
// says Atlas has an AI. A plan whose program is missing or signed out is set up first
// (`PlanSetUp`): Atlas installs the program and opens its own sign-in in the browser.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useRef, useState } from "react";
import type { ModelKeyView, ModelProviderName } from "../../../contract/generated";
import type { PlanName, PlanProgram } from "../../../shared/self-hosting";
import { reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { MODEL_KEY } from "../../api/model-key";
import { useEngineComputer } from "../../api/self-hosted";
import { planKey, planQuery, selfHosting } from "../../api/self-hosting";
import { Icon } from "../../components/icon";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { computerWord } from "../../lib/platform";
import { bringIntoView } from "../../lib/scroll-into-view";
import { Commands, isModelServer, KeyForm } from "../settings";
import { PLAN_WORDS, PlanSetUp, type Stage } from "./PlanSetUp";

export function ChooseAi({ model }: { model: ModelKeyView }) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const queries = useQueryClient();
  const [setting, setSetting] = useState<{ name: PlanName; stage: Stage } | null>(null);
  // The key form, once a row's button opens it: on the first provider, or on My own model.
  const [form, setForm] = useState<KeyFormOn | null>(null);
  const [using, setUsing] = useState<PlanName | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // The set-up a stage belongs to: Back or a new set-up leaves the last one's late answers unshown.
  const run = useRef(0);
  // Add a key's or Set it up's press, until the form it opens is drawn.
  const opening = useRef(false);
  const open = (on: KeyFormOn) => {
    opening.current = form !== on;
    setForm(on);
  };

  /** Runs the plan's subscription in Atlas: the engine checks the program again and keeps the
   * choice, and onboarding goes on once it says Atlas has an AI. */
  const use = async (name: PlanName) => {
    setUsing(name);
    setProblem(null);
    const used = await attempt(engine.once("model_key.use_subscription", { name }));
    if (used.ok) queries.setQueryData(MODEL_KEY, used.value);
    else setProblem(reason(used.error));
    setUsing(null);
  };

  /** Installs the program if it's missing, then its own sign-in in the browser. */
  const setUp = async (name: PlanName, from: PlanProgram) => {
    const mine = ++run.current;
    const show = (stage: Stage) => {
      if (run.current === mine) setSetting({ name, stage });
    };
    const bridge = selfHosting();
    if (from === "missing") {
      show("installing");
      const installed = await attempt(bridge.installPlan(name));
      if (!installed.ok || installed.value !== "done") return show("install-failed");
    }
    show("signing-in");
    const signed = await attempt(bridge.signInPlan(name));
    if (signed.ok && signed.value === "cancelled") return;
    const now = await attempt(bridge.plan(name));
    if (now.ok) queries.setQueryData(planKey(name), now.value);
    show(now.ok && now.value === "signed-in" ? "ready" : "sign-in-failed");
  };

  const back = () => {
    if (setting) void attempt(selfHosting().cancelPlanSignIn(setting.name));
    run.current += 1;
    setSetting(null);
    setProblem(null);
    void queries.invalidateQueries({ queryKey: ["self-hosting", "plan"] });
  };

  if (setting)
    return (
      <PlanSetUp
        name={setting.name}
        stage={setting.stage}
        using={using === setting.name}
        problem={problem}
        onBack={back}
        onTryAgain={(from) => void setUp(setting.name, from)}
        onUse={() => void use(setting.name)}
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
            onUse={() => void use(name)}
            onSetUp={(from) => {
              setProblem(null);
              void setUp(name, from);
            }}
          />
        ))}
        <Row mark={<Icon name="key" size="s" />} title="An AI key" says={keyWords(model)}>
          <Button variant="quiet" onClick={() => open("key")}>
            Add a key
          </Button>
        </Row>
        <Row
          mark={<Icon name="computer" size="s" />}
          title="My own model"
          says={`A model you run with Ollama, LM Studio, llama.cpp or vLLM, on ${computer} or another on your network. Free, but slow without a graphics card.`}
        >
          <Button variant="quiet" onClick={() => open("model-server")}>
            Set it up
          </Button>
        </Row>
      </ul>
      {problem && (
        <p role="alert" className="m-0 max-w-[58ch] text-meta text-ink-2">
          <Commands words={problem} />
        </p>
      )}
      {form && (
        <div
          // Drawn afresh for each row's button, so the form starts on that row's provider.
          key={form}
          // The form opens below the plans: it comes into view, Save included, with the cursor in
          // its first field, so the press shows its result where the user is looking.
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
      <p className="m-0 text-faint text-ink-3">You can switch any time in Settings › Model.</p>
    </TakeoverFrame>
  );
}

/** Which row opened the key form: An AI key, or My own model on the user's own model server. */
type KeyFormOn = "key" | Extract<ModelProviderName, "model-server">;

/** The providers an AI key may be for, as the engine names them: "A, B or C". */
const PROVIDERS = new Intl.ListFormat("en-GB", { type: "disjunction" });

/** What An AI key's row says: the providers, who pays, and the ones whose models offered are
 * free within their free tier. The user's own model server has a row of its own. */
function keyWords(model: ModelKeyView): string {
  const keyed = model.providers.filter((each) => !isModelServer(each));
  const names = PROVIDERS.format(keyed.map((each) => each.shown));
  const free = keyed.filter((each) => each.free_tier).map((each) => each.shown);
  const nothing = free.length
    ? `, or nothing within ${PROVIDERS.format(free.map((each) => `${each}'s`))} free allowance`
    : "";
  return `${names}. You pay that provider for what Atlas uses${nothing}.`;
}

/** What each state of a plan's program says on its row. */
function programSays(name: PlanName, program: PlanProgram | undefined): string {
  const { program: app } = PLAN_WORDS[name];
  const computer = computerWord();
  switch (program) {
    case undefined:
      return `Looking for ${app} on this ${computer}…`;
    case "signed-in":
      return `${app} is signed in on this ${computer}.`;
    case "signed-out":
      return `${app} is on this ${computer} but not signed in to your plan.`;
    case "missing":
      return `${app} isn't on this ${computer} yet. Atlas installs it for you.`;
    default: {
      const _exhaustive: never = program;
      return _exhaustive;
    }
  }
}

function PlanRow({
  name,
  using,
  onUse,
  onSetUp,
}: {
  name: PlanName;
  using: boolean;
  onUse: () => void;
  onSetUp: (from: PlanProgram) => void;
}) {
  const program = useQuery(planQuery(name)).data;
  const words = PLAN_WORDS[name];
  return (
    <Row
      mark={<span className="text-meta font-bold">{words.letter}</span>}
      title={`My ${words.plan} plan`}
      says={programSays(name, program)}
      ready={program === "signed-in"}
    >
      {program === "signed-in" ? (
        <Button variant="primary" disabled={using} onClick={onUse}>
          {using ? `Checking ${words.program}…` : "Use it"}
        </Button>
      ) : (
        <Button variant="quiet" disabled={!program} onClick={() => program && onSetUp(program)}>
          Set it up
        </Button>
      )}
    </Row>
  );
}

function Row({
  mark,
  title,
  says,
  ready = false,
  children,
}: {
  mark: ReactNode;
  title: string;
  says: string;
  ready?: boolean;
  children: ReactNode;
}) {
  return (
    <li
      aria-label={title}
      className="flex items-center gap-3.5 rounded-paper-2 bg-paper-2 px-[18px] py-4 text-left shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <span
        aria-hidden="true"
        className="grid size-9 flex-none place-items-center rounded-paper bg-paper-3 text-ink-2"
      >
        {mark}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-body font-bold text-ink">{title}</span>
        <span className={ready ? "text-meta text-done" : "text-meta text-ink-3"}>{says}</span>
      </span>
      {children}
    </li>
  );
}
