// Home's quiet, signal-triggered model capability nudge: at most one slim row shown only when
// Needs you is empty, no model alert is showing, and real usage justifies it (routines running on
// a subscription plan, or ambient event filtering running on the main language model).
import { useQuery } from "@tanstack/react-query";
import { useBringing } from "../../api/bringing";
import { connectorId, useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { modelKeyQuery } from "../../api/model-key";
import { useRoutines } from "../../api/routines";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { type ModelNudgeKind, useModelNudgeDismissed } from "../../store/dismissed-lines";
import { useNavigator } from "../../store/nav";

const AMBIENT_CONNECTORS = new Set(["google", "microsoft", "slack", "linear"]);
const MIN_ROUTINES_FOR_BG_NUDGE = 2;
const MIN_LLM_DECISION_CHECKS = 5;

interface Nudge {
  kind: ModelNudgeKind;
  icon: IconName;
  title: string;
  detail: string;
  action: () => void;
}

export function HomeModelNudge() {
  const engine = useEngine();
  const navigator = useNavigator();
  const { dismissed, dismiss } = useModelNudgeDismissed();
  const routines = useRoutines().data?.routines ?? [];
  const connectors = useConnectors().data?.connectors ?? [];

  const activeRoutines = routines.filter((routine) => routine.on).length;
  const connectedAmbient = connectors.some(
    (connector) => AMBIENT_CONNECTORS.has(connectorId(connector)) && connector.status === "on",
  );
  const mayNudgeBackground =
    activeRoutines >= MIN_ROUTINES_FOR_BG_NUDGE && !dismissed.has("background");
  const mayNudgeDecision = connectedAmbient && !dismissed.has("decision");

  const model = useQuery({ ...modelKeyQuery(engine), enabled: mayNudgeBackground }).data;
  const bringing = useBringing(mayNudgeDecision).data;

  let nudge: Nudge | null = null;
  if (
    model?.subscription &&
    (!model.background || model.background.mode === "inherit") &&
    activeRoutines >= MIN_ROUTINES_FOR_BG_NUDGE &&
    !dismissed.has("background")
  ) {
    const planName = model.subscription.name === "claude" ? "Claude" : "ChatGPT";
    nudge = {
      kind: "background",
      icon: "clock",
      title: `Routines are using your ${planName} plan`,
      detail: "Add a separate background key so wake-ups don't spend your chat limit.",
      action: () => navigator.go("settings", { tab: "model" }),
    };
  } else if (
    bringing?.decision.effective === "llm" &&
    !bringing.decision.typesafe_configured &&
    (bringing.decision.llm_checks ?? 0) >= MIN_LLM_DECISION_CHECKS &&
    connectedAmbient &&
    !dismissed.has("decision")
  ) {
    nudge = {
      kind: "decision",
      icon: "bolt",
      title: "Event filter is running on your main model",
      detail: "Add a TypeSafe Jev key for faster, cheaper inbox and chat filtering.",
      action: () => navigator.go("settings", { tab: "bringing" }),
    };
  }

  if (!nudge) return null;

  return (
    <section
      aria-label={nudge.title}
      data-home-model-nudge={nudge.kind}
      className="mx-auto flex w-[696px] max-w-full min-w-0 items-center gap-3 rounded-paper bg-paper-2 px-3 py-2.5 text-left text-body shadow-(--shadow-edge)"
    >
      <span
        aria-hidden="true"
        className="flex size-8 flex-none items-center justify-center rounded-paper bg-paper text-ink-2 shadow-(--shadow-line)"
      >
        <Icon name={nudge.icon} size="s" />
      </span>
      <div className="mr-2 flex min-w-0 flex-1 flex-col">
        <p className="m-0 truncate text-body font-medium text-ink" title={nudge.title}>
          {nudge.title}
        </p>
        <p className="m-0 truncate text-meta text-ink-3" title={nudge.detail}>
          {nudge.detail}
        </p>
      </div>
      <span className="flex flex-none items-center gap-1.5">
        <Button size="sm" variant="ghost" onClick={() => dismiss(nudge.kind)}>
          Not now
        </Button>
        <Button size="sm" variant="primary" onClick={nudge.action}>
          Set up
        </Button>
      </span>
    </section>
  );
}
