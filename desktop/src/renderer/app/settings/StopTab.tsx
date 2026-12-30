// Settings › Rules, first: Stop everything, the one key that halts Atlas until the user resumes.
import { useState } from "react";
import type { SafetyState } from "../../../contract/generated";
import { useSafety, useSafetyActions } from "../../api/safety";
import { Icon } from "../../components/icon";
import { ReadFailed, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { FIELD_LOOK } from "../../components/ui/field";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { SettingsFrame } from "./SettingsFrame";
import { CARD, NOT_ANSWERED, notSaved, useOneChange } from "./settings-parts";

export function StopTab() {
  const read = useSafety();
  return (
    <SettingsFrame tab="stop" row="leads">
      {read.data ? (
        <StopEverything state={read.data} />
      ) : read.isError ? (
        <ReadFailed what="whether Atlas is stopped" onRetry={() => void read.refetch()} />
      ) : (
        <Skeleton rows={1} />
      )}
    </SettingsFrame>
  );
}

function StopEverything({ state }: { state: SafetyState }) {
  const offline = useOffline();
  const actions = useSafetyActions();
  const { one, locked } = useOneChange();
  const [reason, setReason] = useState(() => (state.active ? state.reason : ""));
  const [adding, setAdding] = useState(false);

  const toggle = async () => {
    const done = await one(state.active ? actions.resume() : actions.stop(reason));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      return;
    }
    if (state.active) {
      setReason("");
      toast("Atlas resumed.");
    } else {
      setAdding(false);
      toast("Everything is stopped.");
    }
  };

  const says = offline
    ? `${NOT_ANSWERED} Stopping and resuming wait until Atlas is back.`
    : state.active
      ? state.reason
        ? `Every chat, tool and routine is halted: "${state.reason}".`
        : "Every chat, tool and routine is halted until you resume."
      : "Halts every chat, tool and routine until you resume, even after a restart.";
  return (
    <div
      data-ui-anchor="safety-controls"
      className={cn(
        CARD,
        "flex flex-wrap items-center gap-x-4 gap-y-3 p-4",
        state.active && "outline outline-warn/45",
      )}
    >
      <Icon name="stop" className={cn("flex-none", state.active ? "text-warn" : "text-ink-2")} />
      <div className="flex min-w-[150px] flex-1 flex-col gap-0.5">
        <b className="text-body font-medium text-ink">
          {state.active ? "Everything is stopped" : "Stop everything"}
        </b>
        <span className="text-meta text-ink-3">{says}</span>
      </div>
      <span className="ml-auto flex flex-none items-center gap-2">
        {!state.active && !adding && (
          <Button size="sm" variant="ghost" disabled={locked} onClick={() => setAdding(true)}>
            Add a reason
          </Button>
        )}
        <Button
          size="sm"
          variant={state.active ? "primary" : "sever"}
          aria-label={state.active ? undefined : "Stop everything"}
          disabled={locked}
          onClick={() => void toggle()}
        >
          {state.active ? "Resume Atlas" : "Stop"}
        </Button>
      </span>
      {!state.active && adding && (
        <input
          type="text"
          aria-label="Why you're stopping"
          autoFocus
          value={reason}
          maxLength={240}
          disabled={locked}
          placeholder="Why, for your own record"
          onChange={(event) => setReason(event.target.value)}
          className={cn(FIELD_LOOK, "h-9 basis-full px-3 text-body")}
        />
      )}
    </div>
  );
}
