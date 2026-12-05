// Which AI should Atlas use?, onboarding's first screen on a Self-hosted Atlas with no AI yet
// (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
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
import { bringIntoView } from "../../lib/scroll-into-view";
import { Commands, isModelServer, KeyForm } from "../settings";
import { ChoiceRow } from "./ChoiceRow";
import { PLAN_WORDS, PlanSetUp, type Stage } from "./PlanSetUp";

export function ChooseAi({ model }: { model: ModelKeyView }) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const queries = useQueryClient();
  const [setting, setSetting] = useState<{ name: PlanName; stage: Stage } | null>(null);
  const [form, setForm] = useState<KeyFormOn | null>(null);
  const [using, setUsing] = useState<PlanName | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const run = useRef(0);
  const opening = useRef(false);
  const open = (on: KeyFormOn) => {
    opening.current = form !== on;
    setForm(on);
  };

  const use = async (name: PlanName) => {
    setUsing(name);
    setProblem(null);
    const used = await attempt(engine.once("model_key.use_subscription", { name }));
    if (used.ok) queries.setQueryData(MODEL_KEY, used.value);
    else setProblem(reason(used.error));
    setUsing(null);
  };

  const setUp = async (name: PlanName, from: PlanProgram) => {
    const mine = ++run.current;
    const show = (stage: Stage) => {
      if (run.current === mine) setSetting({ name, stage });
    };
    const bridge = selfHosting();
    if (from === "missing") {
      show("installing");
      const installed = await attempt(bridge.installPlan(name));
      if (run.current !== mine) return;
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
        <ChoiceRow mark={<Icon name="key" size="s" />} title="An AI key" says={keyWords(model)}>
          <Button variant="quiet" onClick={() => open("key")}>
            Add a key
          </Button>
        </ChoiceRow>
        <ChoiceRow
          mark={<Icon name="computer" size="s" />}
          title="My own model"
          says={`A model you run with Ollama, LM Studio, llama.cpp or vLLM, on ${computer} or another on your network. Free, but slow without a graphics card.`}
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
      <p className="m-0 text-faint text-ink-3">You can switch any time in Settings › Model.</p>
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

function programSays(name: PlanName, program: PlanProgram | undefined, computer: string): string {
  const { program: app } = PLAN_WORDS[name];
  switch (program) {
    case undefined:
      return `Looking for ${app} on ${computer}…`;
    case "signed-in":
      return `${app} is signed in on ${computer}.`;
    case "signed-out":
      return `${app} is on ${computer} but not signed in to your plan.`;
    case "missing":
      return `${app} isn't on ${computer} yet. Atlas installs it for you.`;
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
  const computer = useEngineComputer();
  const words = PLAN_WORDS[name];
  return (
    <ChoiceRow
      mark={<span className="text-meta font-bold">{words.letter}</span>}
      title={`My ${words.plan} plan`}
      says={programSays(name, program, computer)}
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
    </ChoiceRow>
  );
}
