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
import { type ReactNode, useRef, useState } from "react";
import type {
  ModelKeyProgramsView,
  ModelKeyView,
  ReasoningEffort,
} from "../../../contract/generated";
import type { PlanName, PlanProgram, SignInFolder } from "../../../shared/self-hosting";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { localServersQuery, MODEL_KEY, PROGRAMS, programsQuery } from "../../api/model-key";
import { useEngineComputer, useEngineHere } from "../../api/self-hosted";
import { planKey, planQuery, selfHosting } from "../../api/self-hosting";
import { ClaudeRiskBadge, ClaudeRiskNote, ClaudeRiskNotice } from "../../components/claude-risk";
import { Icon } from "../../components/icon";
import { ProviderMark } from "../../components/provider-mark";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { attempt } from "../../lib/attempt";
import { bringIntoView } from "../../lib/scroll-into-view";
import {
  accountWords,
  capital,
  Commands,
  FIELD,
  isModelServer,
  KeyForm,
  Segmented,
} from "../settings";
import { ChoiceRow } from "./ChoiceRow";
import { PLAN_WORDS, PlanSetUp, type Stage } from "./PlanSetUp";
import { PlanSetUpThere } from "./PlanSetUpThere";

const EFFORT_OPTIONS: readonly { value: ReasoningEffort; label: string }[] = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "max", label: "Max" },
];
const CUSTOM_MODEL = "__custom__";

type OpenRow = PlanName | "key" | "model-server";

export function ChooseAi({ model, foot }: { model: ModelKeyView; foot?: ReactNode }) {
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
  // Which row's inline configuration drawer is expanded.
  const [openRow, setOpenRow] = useState<OpenRow | null>(null);
  const [using, setUsing] = useState<PlanName | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const currentSetUp = useRef(0);
  const opening = useRef(false);
  const toggleRow = (target: OpenRow) => {
    opening.current = openRow !== target;
    setOpenRow((prev) => (prev === target ? null : target));
    setProblem(null);
  };

  /** Runs the plan's subscription in Atlas with optional model and reasoning effort: persists both
   * before updating the model query so onboarding advances only once everything is saved. */
  const use = async (
    name: PlanName,
    how: {
      token?: string;
      sign_in?: SignInFolder;
      model?: string | null;
      effort?: ReasoningEffort;
    },
  ) => {
    setUsing(name);
    setProblem(null);
    const { effort, model: chosenModel, ...rest } = how;
    const used = await attempt(
      engine.once("model_key.use_subscription", {
        name,
        ...rest,
        ...(chosenModel ? { model: chosenModel } : {}),
      }),
    );
    if (!used.ok) {
      setProblem(reason(used.error));
      setUsing(null);
      return;
    }
    let next = used.value instanceof AlreadyDone ? null : used.value;
    if (next && effort && effort !== (next.effort ?? "medium")) {
      const applied = await attempt(engine.once("model_key.set_effort", { effort }));
      if (applied.ok && !(applied.value instanceof AlreadyDone)) next = applied.value;
    }
    if (next) queries.setQueryData(MODEL_KEY, next);
    else void queries.invalidateQueries({ queryKey: MODEL_KEY });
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
        models={programs.data?.[setting.name].models ?? []}
        defaultEffort={model.effort ?? "medium"}
        using={using === setting.name}
        problem={problem}
        onBack={back}
        onTryAgain={(from) => void setUp(setting.name, from, setting.folder)}
        onUse={(choice) =>
          void use(setting.name, {
            sign_in: setting.folder,
            model: choice?.model ?? null,
            ...(choice?.effort !== undefined ? { effort: choice.effort } : {}),
          })
        }
      />
    );

  const keyDrawer = (provider?: "model-server") => (
    <div
      key={provider ?? "key"}
      ref={(box) => {
        if (!box || !opening.current) return;
        opening.current = false;
        bringIntoView(box, { smooth: true });
        box.querySelector<HTMLElement>("select, input")?.focus({ preventScroll: true });
      }}
      className="text-left"
    >
      <KeyForm shown={model} provider={provider} />
    </div>
  );

  return (
    <TakeoverFrame center foot={foot}>
      <div className="flex flex-col items-center gap-2">
        <h1 className="m-0 font-display text-page font-normal">Choose your AI</h1>
        <p className="m-0 max-w-[52ch] text-body text-ink-2">
          Connect a subscription, paste an API key, or use a local model.
        </p>
      </div>
      <ul
        aria-label="Which AI"
        className="m-0 flex w-full max-w-[560px] list-none flex-col overflow-hidden rounded-[14px] bg-paper-2 p-0 shadow-(--shadow-card)"
      >
        {(["chatgpt", "claude"] as const).map((name) => (
          <PlanRow
            key={name}
            name={name}
            open={openRow === name}
            defaultEffort={model.effort ?? "medium"}
            using={using === name}
            onToggle={() => toggleRow(name)}
            onUseApiKey={() => setOpenRow("key")}
            onUse={(choice) =>
              void use(name, {
                sign_in: "program",
                model: choice?.model ?? null,
                ...(choice?.effort !== undefined ? { effort: choice.effort } : {}),
              })
            }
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
        <ChoiceRow
          mark={<Icon name="key" size="s" />}
          title="API key"
          says={keyWords(model)}
          open={openRow === "key"}
          onToggle={() => toggleRow("key")}
          drawer={keyDrawer()}
        >
          {openRow !== "key" && (
            <Button size="sm" variant="quiet" onClick={() => toggleRow("key")}>
              Add key
            </Button>
          )}
        </ChoiceRow>
        <ChoiceRow
          mark={<Icon name="computer" size="s" />}
          title="Local model"
          says={
            localServers.length > 0
              ? `Found ${localServers.map((s) => (s.models.length > 0 ? `${s.name} (${s.models[0]})` : s.name)).join(" and ")} on ${computer}.`
              : `Ollama, LM Studio, llama.cpp, or vLLM on ${computer} or your network.`
          }
          open={openRow === "model-server"}
          onToggle={() => toggleRow("model-server")}
          drawer={keyDrawer("model-server")}
        >
          {openRow !== "model-server" && (
            <Button size="sm" variant="quiet" onClick={() => toggleRow("model-server")}>
              Connect
            </Button>
          )}
        </ChoiceRow>
      </ul>
      {problem && (
        <p role="alert" className="m-0 max-w-[58ch] text-meta text-ink-2">
          <Commands words={problem} />
        </p>
      )}
      <p className="m-0 text-faint text-ink-3">You can switch any time in Settings › Models.</p>
    </TakeoverFrame>
  );
}

const PROVIDERS = new Intl.ListFormat("en-GB", { type: "disjunction" });

function keyWords(model: ModelKeyView): string {
  const keyed = model.providers.filter((each) => !isModelServer(each));
  return PROVIDERS.format(keyed.map((each) => each.shown));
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
        : `${app} isn't on ${computer} yet. Connect to see how to install it there.`;
    default: {
      const _exhaustive: never = found.program;
      return _exhaustive;
    }
  }
}

function PlanRow({
  name,
  open,
  defaultEffort,
  using,
  onToggle,
  onUseApiKey,
  onUse,
  onSetUp,
  onOtherAccount,
}: {
  name: PlanName;
  open: boolean;
  defaultEffort: ReasoningEffort;
  using: boolean;
  onToggle: () => void;
  onUseApiKey: () => void;
  onUse: (choice?: { model?: string | null; effort?: ReasoningEffort }) => void;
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
  const signedIn = found?.program === "signed-in";
  const isClaude = name === "claude";
  const account = accountWords(name, programs?.[name].account);
  const models = programs?.[name].models ?? [];
  const [selectedModel, setSelectedModel] = useState("");
  const [customModel, setCustomModel] = useState("");
  const [effort, setEffort] = useState<ReasoningEffort>(defaultEffort);
  const [confirmingRisk, setConfirmingRisk] = useState(false);
  const effectiveModel = selectedModel === CUSTOM_MODEL ? customModel.trim() : selectedModel.trim();

  const riskBox = (
    <ClaudeRiskNotice>
      {!open && (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="primary"
            disabled={using}
            onClick={() => {
              setConfirmingRisk(false);
              onUse({ effort });
            }}
          >
            {using ? `Checking ${words.program}…` : "I understand, use Claude"}
          </Button>
          <Button
            size="sm"
            variant="quiet"
            disabled={using}
            onClick={() => {
              setConfirmingRisk(false);
              onUseApiKey();
            }}
          >
            Use API key instead
          </Button>
        </div>
      )}
    </ClaudeRiskNotice>
  );

  return (
    <ChoiceRow
      mark={<ProviderMark provider={name} />}
      title={words.plan}
      badge={isClaude ? <ClaudeRiskBadge /> : undefined}
      says={programSays(name, found, computer, account)}
      note={isClaude ? <ClaudeRiskNote /> : undefined}
      ready={signedIn}
      open={signedIn && (open || confirmingRisk)}
      onToggle={
        signedIn
          ? () => {
              setConfirmingRisk(false);
              onToggle();
            }
          : undefined
      }
      drawer={
        signedIn ? (
          open ? (
            <div className="flex flex-col gap-3">
              {isClaude && riskBox}
              {found.at === "here" && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-inset border border-hair-2 bg-paper-2 px-3 py-2 text-meta">
                  <span className="min-w-0 truncate text-ink">
                    {account ? capital(account) : `${words.program} signed in`}
                  </span>
                  <Button size="sm" variant="ghost" disabled={using} onClick={onOtherAccount}>
                    Use a different account
                  </Button>
                </div>
              )}
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
                <div className="flex flex-col gap-1">
                  <label
                    htmlFor={`onb-model-${name}`}
                    className="text-faint font-medium text-ink-2"
                  >
                    Model
                  </label>
                  <Select
                    className="w-full"
                    id={`onb-model-${name}`}
                    aria-label={`${words.plan} model`}
                    value={selectedModel}
                    disabled={using}
                    onChange={(event) => setSelectedModel(event.target.value)}
                  >
                    <option value="">Default ({words.plan})</option>
                    {models.map((each) => (
                      <option key={each} value={each}>
                        {each}
                      </option>
                    ))}
                    <option value={CUSTOM_MODEL}>Custom model ID…</option>
                  </Select>
                  {selectedModel === CUSTOM_MODEL && (
                    <input
                      aria-label={`${words.plan} custom model`}
                      className={FIELD}
                      type="text"
                      value={customModel}
                      disabled={using}
                      placeholder="Enter model ID"
                      onChange={(event) => setCustomModel(event.target.value)}
                    />
                  )}
                </div>
                <div className="flex flex-col gap-1">
                  <span className="text-faint font-medium text-ink-2">Effort</span>
                  <Segmented
                    label={`${words.plan} reasoning effort`}
                    value={effort}
                    options={EFFORT_OPTIONS}
                    disabled={using}
                    onChange={setEffort}
                  />
                </div>
              </div>
              <div className="flex items-center justify-end gap-2">
                {isClaude && (
                  <Button size="sm" variant="quiet" disabled={using} onClick={onUseApiKey}>
                    Use API key instead
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="primary"
                  disabled={using}
                  onClick={() => onUse({ model: effectiveModel || null, effort })}
                >
                  {using
                    ? `Checking ${words.program}…`
                    : isClaude
                      ? "I understand, use Claude"
                      : "Continue"}
                </Button>
              </div>
            </div>
          ) : confirmingRisk ? (
            riskBox
          ) : undefined
        ) : undefined
      }
    >
      {signedIn ? (
        !open ? (
          <span className="flex flex-none items-center gap-1.5">
            <Button
              size="sm"
              variant="ghost"
              disabled={using}
              onClick={() => {
                setConfirmingRisk(false);
                onToggle();
              }}
            >
              Configure
            </Button>
            <Button
              size="sm"
              variant={isClaude ? "quiet" : "primary"}
              disabled={using}
              onClick={() => {
                if (isClaude) setConfirmingRisk((was) => !was);
                else onUse({ effort });
              }}
            >
              {using ? `Checking ${words.program}…` : "Continue"}
            </Button>
          </span>
        ) : null
      ) : (
        <Button size="sm" variant="quiet" disabled={!found} onClick={() => found && onSetUp(found)}>
          Connect
        </Button>
      )}
    </ChoiceRow>
  );
}
