// Setting up Atlas on this Mac (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md):
// the installer main runs, followed as a checklist (`set-up-words.ts`), then Next, which opens
// Atlas again on the engine it set up (main's own lines are made as it starts), where onboarding
// asks which AI Atlas uses. A failure says what went wrong in plain words, with Try again, and on
// a Mac without Apple's command line tools a key that asks macOS for them.
import { useState } from "react";
import { selfHosting } from "../../api/self-hosting";
import { Orb } from "../../components/orb/Orb";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { onMac } from "../../lib/platform";
import { useSetUp } from "../../store/self-hosting";
import { useScreenMeta } from "../shell/screen-meta";
import { SetUpChecklist } from "./SetUpChecklist";
import { failureOf, rowStates } from "./set-up-words";

export function SettingUpHere() {
  useScreenMeta({ crumbs: [["Setting up"]] });
  const setUp = useSetUp();
  const [reopening, setReopening] = useState(false);
  const [stuck, setStuck] = useState(false);
  const states = rowStates(setUp);
  const failure = setUp.phase === "failed" ? failureOf(setUp.code, onMac()) : null;

  const next = async () => {
    setReopening(true);
    const reopened = await attempt(window.atlas.signIn.reopen());
    if (!reopened.ok) {
      setStuck(true);
      setReopening(false);
    }
  };

  return (
    <TakeoverFrame center>
      <Orb
        size={72}
        state={setUp.phase === "running" || setUp.phase === "idle" ? "working" : undefined}
      />
      <div className="flex flex-col items-center gap-2">
        <h1 className="m-0 font-display text-page font-normal">Setting up Atlas on this Mac</h1>
        <p className="m-0 text-body text-ink-2">About a minute, once. You can leave this open.</p>
      </div>
      {failure ? (
        <div className="flex max-w-[52ch] flex-col items-center gap-4">
          <p role="alert" className="m-0 text-body text-ink-2">
            {failure.says}
          </p>
          <div className="flex gap-2">
            {failure.appleTools && (
              <Button variant="quiet" onClick={() => void selfHosting().getAppleTools()}>
                Get Apple&apos;s tools
              </Button>
            )}
            <Button variant="primary" onClick={() => void selfHosting().setUp()}>
              Try again
            </Button>
          </div>
        </div>
      ) : (
        <SetUpChecklist label="Setting up" states={states} />
      )}
      <p className="m-0 max-w-[52ch] text-faint text-ink-3">
        Atlas lives in your home folder. Nothing you do in Atlas leaves this Mac except to the apps
        and AI you connect.
      </p>
      {setUp.phase === "done" && (
        <Button variant="primary" disabled={reopening} onClick={() => void next()}>
          Next
        </Button>
      )}
      {stuck && (
        <p role="alert" className="m-0 text-faint text-ink-3">
          Atlas couldn&apos;t open again by itself. Quit Atlas and open it again.
        </p>
      )}
    </TakeoverFrame>
  );
}
