// How a reply that failed or waits on the user's own AI ends: what Settings › Language offers.
import { useQuery } from "@tanstack/react-query";
import { heldOn } from "../../../shared/no-ai";
import { useEngine } from "../../api/engine-context";
import { modelKeyQuery } from "../../api/model-key";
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
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <p role="alert" className="m-0 text-faint text-ink-3">
        {line}
      </p>
      <Button size="sm" variant="quiet" onClick={() => navigator.go("settings", { tab: "model" })}>
        Open Settings › Language
      </Button>
    </div>
  );
}
