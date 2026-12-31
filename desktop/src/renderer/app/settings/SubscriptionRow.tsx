// Subscription row & form (primary and backup) inside Settings › Models › Language.
import { ServiceMark } from "./ServiceMark";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type {
  ModelKeyView,
  SignInFolder,
  SubscriptionName,
  SubscriptionProgramView,
} from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { MODEL_KEY, PROGRAMS } from "../../api/model-key";
import { usePlanUsage } from "../../api/plan-usage";
import { ClaudeRiskNotice } from "../../components/claude-risk";
import { Icon } from "../../components/icon";
import { PlanLimits } from "../../components/plan-limits";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { ModelPicker } from "./ModelPicker";
import { CUSTOM_VALUE, mergeModelChoices, MODEL_INPUT } from "./model-fields";
import { ForAtlasRow, PLAN_PROGRAM, UpdatePlanRow, useForAtlas } from "./PlanAccount";
import { Commands, ROWS, StatusDot } from "./settings-parts";
import { FIELD_GROUP } from "../../components/ui/field";

export function SubscriptionRow({
  shown,
  name,
  programData,
  account,
  open,
  onToggle,
  onClose,
}: {
  shown: ModelKeyView;
  name: SubscriptionName;
  programData: SubscriptionProgramView | undefined;
  account: string | null;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
}) {
  const active = shown.subscription?.name === name;
  const backup = shown.waterfall?.backup?.name === name;
  const connected = active || backup;
  const switches = (shown.waterfall?.at_limit ?? "switch") === "switch";
  const savedModel = active
    ? (shown.subscription?.model ?? "")
    : backup
      ? (shown.waterfall?.backup?.model ?? "")
      : "";
  const { plan, program } = PLAN_PROGRAM[name];
  const usage = usePlanUsage([], connected)?.plans.find((each) => each.name === name);
  const subtitle = active
    ? [savedModel || "Default model", account].filter(Boolean).join(" · ")
    : backup
      ? [savedModel || "Default model", account, switches && "Automatic fallback"]
          .filter(Boolean)
          .join(" · ")
      : account || `${program} on this computer`;

  return (
    <div data-ui-anchor={`sub-${name}`}>
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="group flex min-h-[56px] w-full items-center gap-3.5 px-4 py-2.5 text-left transition-colors hover:bg-paper"
      >
        <ServiceMark name={plan} />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="flex flex-wrap items-center gap-2 text-body font-medium text-ink">
            {plan}
            {active && <Chip tone="ok">Active</Chip>}
            {backup && <Chip tone="plain">Backup</Chip>}
            {name === "claude" && (
              <span className="text-faint font-normal text-ink-3">At your own risk</span>
            )}
          </span>
          <span className="text-faint text-ink-3 [overflow-wrap:anywhere]">{subtitle}</span>
        </span>
        <span className="flex flex-none items-center gap-2.5">
          <StatusDot tone={connected ? "ok" : "muted"}>
            {active ? "Connected" : backup ? "Backup" : "Connect"}
          </StatusDot>
          <Icon
            name="chev"
            size="xs"
            className={cn("text-ink-4 transition-transform", open && "rotate-90")}
          />
        </span>
      </button>
      {connected && usage && (
        <section aria-label={`${plan} limits`} className="px-4 pb-3.5">
          <PlanLimits plan={usage} />
        </section>
      )}
      {open && (
        <SubscriptionForm
          shown={shown}
          name={name}
          programData={programData}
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
  programData,
  savedModel,
  onClose,
}: {
  shown: ModelKeyView;
  name: SubscriptionName;
  programData: SubscriptionProgramView | undefined;
  savedModel: string;
  onClose: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const forAtlasOffered = useForAtlas();
  const active = shown.subscription?.name === name;
  const backup = shown.waterfall?.backup?.name === name;
  const canConnectAsBackup = Boolean(
    shown.subscription && shown.subscription.name !== name && !backup,
  );
  const hasUpdate = Boolean(programData?.latest_version && programData?.update);
  const [selected, setSelected] = useState(savedModel);
  const [customModel, setCustomModel] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { plan, program } = PLAN_PROGRAM[name];

  const choices = mergeModelChoices(
    programData?.model_choices,
    programData?.models_listed ? [] : (programData?.models ?? []),
    selected || savedModel,
  );
  const effectiveModel = selected === CUSTOM_VALUE ? customModel.trim() : selected.trim();

  const refresh = async () => {
    setRefreshing(true);
    const fresh = await attempt(engine.request("model_key.programs", { refresh: true }));
    setRefreshing(false);
    if (!fresh.ok) toast(reason(fresh.error));
    else queries.setQueryData(PROGRAMS, fresh.value);
  };

  const apply = async (
    how: { token?: string; sign_in?: SignInFolder; role?: "primary" | "backup" } = {},
  ) => {
    setBusy(true);
    setProblem(null);
    const role = how.role ?? (backup ? "backup" : "primary");
    const params = {
      name,
      ...(how.token ? { token: how.token } : {}),
      ...(how.sign_in ? { sign_in: how.sign_in } : {}),
      role,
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
    const label = role === "backup" ? `${plan} backup` : `${plan} subscription`;
    toast(effectiveModel ? `Connected ${label} (${effectiveModel}).` : `Connected ${label}.`);
    onClose();
  };

  const makePrimary = async () => {
    setBusy(true);
    setProblem(null);
    const done = await attempt(engine.once("model_key.swap_subscriptions", {}));
    setBusy(false);
    if (!done.ok) {
      setProblem(reason(done.error));
      return;
    }
    if (done.value instanceof AlreadyDone) void queries.invalidateQueries({ queryKey: MODEL_KEY });
    else queries.setQueryData(MODEL_KEY, done.value);
    toast(`${plan} is now primary.`);
    onClose();
  };

  const disconnect = async () => {
    setBusy(true);
    setProblem(null);
    const done = await attempt(engine.once("model_key.leave_subscription", { name }));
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
        <ModelPicker
          label={`${plan} model`}
          filterLabel={`Filter ${plan} models`}
          refreshLabel={`Refresh ${plan} models`}
          choices={choices}
          value={selected}
          onChange={setSelected}
          defaultOption={`Default (${program})`}
          disabled={busy}
          refreshing={refreshing}
          refreshDisabled={offline}
          onRefresh={() => void refresh()}
          listedNote={programData?.models_listed ? `${choices.length} live` : null}
        />
        {selected === CUSTOM_VALUE ? (
          <label className={FIELD_GROUP}>
            <span className="text-faint font-medium text-ink-3">Custom model ID</span>
            <input
              aria-label={`${plan} custom model`}
              className={`${MODEL_INPUT} font-mono`}
              type="text"
              spellCheck={false}
              value={customModel}
              disabled={busy}
              placeholder={choices[0]?.name ?? "Enter model ID"}
              onChange={(event) => setCustomModel(event.target.value)}
            />
          </label>
        ) : name === "claude" ? (
          <label className={FIELD_GROUP}>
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
      {(hasUpdate || forAtlasOffered) && (
        <ul className={ROWS}>
          <UpdatePlanRow
            name={name}
            programData={programData}
            busy={busy || refreshing}
            onUpdated={refresh}
          />
          <ForAtlasRow
            name={name}
            shown={shown}
            busy={busy}
            onUse={(signIn) => apply({ sign_in: signIn })}
            onProblem={setProblem}
          />
        </ul>
      )}
      {problem && (
        <p role="alert" className="m-0 text-faint text-ink-2">
          <Commands words={problem} />
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {((active && !shown.subscription?.in_config) || backup) && (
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
          {backup && !shown.subscription?.in_config && (
            <Button
              type="button"
              size="sm"
              variant="quiet"
              disabled={busy || offline}
              onClick={() => void makePrimary()}
            >
              Make primary
            </Button>
          )}
        </div>
        <div className="flex items-center gap-2">
          {canConnectAsBackup && (
            <Button
              type="button"
              size="sm"
              variant="quiet"
              disabled={busy || offline}
              onClick={() => {
                const sent = token.trim();
                setToken("");
                void apply({
                  ...(sent ? { token: sent } : { sign_in: "program" }),
                  role: "backup",
                });
              }}
            >
              Connect as backup
            </Button>
          )}
          <Button type="submit" size="sm" variant="primary" disabled={busy || offline}>
            {busy ? "Connecting…" : active || backup ? "Save" : "Connect"}
          </Button>
        </div>
      </div>
    </form>
  );
}
