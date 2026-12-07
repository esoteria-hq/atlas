// Updating Atlas on this Mac after the app updated itself
// (docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md).
import type { ReactNode } from "react";
import { selfHosting } from "../../api/self-hosting";
import { Orb } from "../../components/orb/Orb";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { computerWord } from "../../lib/platform";
import { useEngineUpdate } from "../../store/self-hosting";
import type { EngineUpdate } from "../../../shared/self-hosting";
import { SetUpChecklist } from "./SetUpChecklist";
import { rowStates, updateFailureOf } from "./set-up-words";

type Holding = Extract<EngineUpdate, { phase: "running" | "failed" }>;

export function EngineUpdateHold({ children }: { children: ReactNode }) {
  const update = useEngineUpdate();
  const held = update.phase === "running" || update.phase === "failed" ? update : null;
  return (
    <>
      <div inert={held !== null} className="contents">
        {children}
      </div>
      {held && <EngineUpdating update={held} />}
    </>
  );
}

function EngineUpdating({ update }: { update: Holding }) {
  const computer = computerWord();
  return (
    <div
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="engine-update"
      className="fixed inset-0 z-95 overflow-auto bg-paper"
    >
      <TakeoverFrame center>
        <Orb size={72} state={update.phase === "running" ? "working" : undefined} />
        <div className="flex flex-col items-center gap-2">
          <h1 id="engine-update" className="m-0 font-display text-page font-normal">
            Updating Atlas on this {computer}
          </h1>
          <p className="m-0 max-w-[52ch] text-body text-ink-2">
            Atlas updated to {update.to}, so Atlas on this {computer} is updating too. Your chats,
            data and keys stay as they are.
          </p>
        </div>
        {update.phase === "failed" ? (
          <div className="flex max-w-[52ch] flex-col items-center gap-4">
            <p role="alert" className="m-0 text-body text-ink-2">
              {updateFailureOf(update.code, computer)}
            </p>
            <div className="flex gap-2">
              <Button
                variant="quiet"
                onClick={() => void attempt(selfHosting().skipEngineUpdate())}
              >
                Not now
              </Button>
              <Button
                variant="primary"
                onClick={() => void attempt(selfHosting().updateEngineAgain())}
              >
                Try again
              </Button>
            </div>
          </div>
        ) : (
          <SetUpChecklist
            label="Updating"
            states={rowStates({ phase: "running", step: update.step })}
          />
        )}
      </TakeoverFrame>
    </div>
  );
}
