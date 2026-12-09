// How a reply that failed or waits on the user's own AI ends: what Settings › Language offers.
import { useQuery } from "@tanstack/react-query";
import { heldOn } from "../../../shared/no-ai";
import { useEngine } from "../../api/engine-context";
import { modelKeyQuery } from "../../api/model-key";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { ERRORS } from "../../store/chat-transcript";
import { useNavigator } from "../../store/nav";

export function HeldOnYourKey({ error }: { error: string }) {
  const engine = useEngine();
  const navigator = useNavigator();
  const read = useQuery(modelKeyQuery(engine));
  if (!read.data && read.fetchStatus === "fetching") return null;
  const on = read.data ? heldOn(read.data) : "key";
  const line =
    on === "no-ai" ? ERRORS.heldOnNoAi : on === "subscription" ? error : ERRORS.heldOnYourKey;
  return (
    <div className="reply-error-card flex max-w-[560px] flex-col gap-2.5 rounded-sheet bg-paper px-[15px] py-[13px] shadow-[inset_0_0_0_1px_var(--color-hair)]">
      <div className="flex items-start gap-2.5">
        <span
          aria-hidden="true"
          className="mt-0.5 grid size-7 flex-none place-items-center rounded-[10px] bg-paper-3 text-ink-2"
        >
          <Icon name="info" size="xs" />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <p className="m-0 text-meta leading-[1.35] font-medium text-ink">
            AI provider needs attention
          </p>
          <p role="alert" className="m-0 text-faint leading-[1.45] text-ink-3">
            {line}
          </p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 pl-[38px]">
        <Button
          size="sm"
          variant="quiet"
          onClick={() => navigator.go("settings", { tab: "model" })}
        >
          Open Settings › Language
        </Button>
      </div>
    </div>
  );
}
