// Home's inline model status banner: shown right under the greeting whenever Atlas's AI model
// can't run (usage limit hit, no model assigned, subscription signed out, key refused, or outage).
import { useHealth } from "../../api/health";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";

export function HomeModelStatus() {
  const health = useHealth();
  const alert = health.data;
  const navigator = useNavigator();
  if (alert?.kind !== "model") return null;

  const action =
    alert.action === "start_plan"
      ? { label: "Start a plan", run: () => void window.atlas.account.startPlan() }
      : alert.action === "open_model"
        ? {
            label: alert.modelKind === "plan_limit" ? "Switch model" : "Open Settings › Models",
            run: () => navigator.go("settings", { tab: "model" }),
          }
        : undefined;

  return (
    <div
      role="status"
      aria-label="Atlas's health"
      data-model-banner=""
      className="mx-auto mt-1 flex w-full max-w-[560px] items-start justify-between gap-3 rounded-[14px] border border-hair bg-paper-2 px-4 py-3 text-left"
    >
      <div className="flex min-w-0 items-start gap-2.5">
        <Icon name="alert" size="s" className="mt-[3px] shrink-0 text-ink-2" />
        <div className="min-w-0">
          <p className="m-0 text-row font-medium text-ink">
            {alert.text}.{alert.detail ? " " : ""}
          </p>
          {alert.detail && (
            <p className="m-0 mt-0.5 text-meta leading-[1.45] text-ink-3">{alert.detail}</p>
          )}
        </div>
      </div>
      {action && (
        <Button size="sm" variant="quiet" className="shrink-0" onClick={action.run}>
          {action.label}
        </Button>
      )}
    </div>
  );
}
