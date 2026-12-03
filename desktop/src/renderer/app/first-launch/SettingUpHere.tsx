// Setting up Atlas on this Mac or Linux computer (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md):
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
import { computerWord } from "../../lib/platform";
import { useSetUp } from "../../store/self-hosting";
import { useScreenMeta } from "../shell/screen-meta";
import type { NoBrowser } from "../../../shared/self-hosting";
import { SetUpChecklist } from "./SetUpChecklist";
import { failureOf, rowStates } from "./set-up-words";

export function SettingUpHere() {
  useScreenMeta({ crumbs: [["Setting up"]] });
  const setUp = useSetUp();
  const [reopening, setReopening] = useState(false);
  const [stuck, setStuck] = useState(false);
  const states = rowStates(setUp);
  const computer = computerWord();
  const failure = setUp.phase === "failed" ? failureOf(setUp.code, computer) : null;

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
        <h1 className="m-0 font-display text-page font-normal">
          Setting up Atlas on this {computer}
        </h1>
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
      {setUp.phase === "done" && setUp.browser && <NoBrowserYet browser={setUp.browser} />}
      <p className="m-0 max-w-[52ch] text-faint text-ink-3">
        Atlas lives in your home folder. Nothing you do in Atlas leaves this {computer} except to
        the apps and AI you connect.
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

/** Atlas runs but can't browse yet (the installer's exit 10): the installer's words for why, the
 * command that fixes it when there is one, and Try again, which runs the installer once more and
 * picks up what the command installed. Next still goes on without a browser. */
function NoBrowserYet({ browser }: { browser: NoBrowser }) {
  const command = browser.command;
  const [copied, setCopied] = useState(false);
  const copy = async (text: string) => {
    const done = await attempt(navigator.clipboard.writeText(text));
    setCopied(done.ok);
  };
  return (
    <section
      aria-label="Atlas can't browse yet"
      className="flex w-full max-w-[52ch] flex-col items-center gap-3"
    >
      <p className="m-0 text-body text-ink-2">{browser.says}</p>
      {command && (
        <div className="flex w-full items-start gap-2 rounded-paper-2 bg-paper-2 p-3 text-left shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
          <code className="min-w-0 flex-1 font-mono text-faint break-all text-ink select-text">
            {command}
          </code>
          <Button variant="quiet" onClick={() => void copy(command)}>
            {copied ? "Copied" : "Copy"}
          </Button>
        </div>
      )}
      <p className="m-0 text-meta text-ink-3">
        {command ? "Then Try again, and Atlas uses it." : "Try again, or go on and browse later."}
      </p>
      <Button variant="quiet" onClick={() => void selfHosting().setUp()}>
        Try again
      </Button>
    </section>
  );
}
