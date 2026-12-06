// Signed out (old Atlas apps/desktop/src/renderer/views/atlas/SeatLockedScreen.tsx; old Atlas
// ADR-623): the server refused this computer's sign-in, or it was never signed in (then Welcome to
// Atlas: the orb, what Atlas is, Continue with Google leading in ink over Continue with Microsoft,
// the browser going straight to that provider), so Atlas has stopped here. A takeover with Sign in, which signs this computer in
// through the rep's browser (main/browser-sign-in.ts) and opens Atlas again with its new key, and
// Check again, which asks the server again. The window goes back where it belongs once the server
// takes the sign-in (see useReachChanges). A self-hosted Atlas has no Esoteria sign-in to go
// through: it asks for `atlas setup` again, then Check again. Where Atlas can run on this computer,
// Welcome has one key, Get started, which sets Atlas up here, and no sign-in
// (docs/adr/2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md).
import { useStore } from "@nanostores/react";
import { useState } from "react";
import { selfHosting } from "../../api/self-hosting";
import { runsHere } from "../../../shared/self-hosting";
import { Icon } from "../../components/icon";
import { Orb } from "../../components/orb/Orb";
import { ProviderMark } from "../../components/provider-mark";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import type { SignInProvider } from "../../../preload/bridge";
import type { SignInVerdict } from "../../api/sign-in";
import { useSelfHosted } from "../../api/self-hosted";
import { attempt } from "../../lib/attempt";
import { computerWord, onLinux } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { useScreenMeta } from "../shell/screen-meta";
import { landingPlace } from "../onboarding";
import { focusOnShow } from "../shell/keep-place";

/** Where signing in stands: nothing pressed yet (null), asking the server ("checking"), waiting
 * for the browser ("waiting"), or how the last try ended: the server's verdict, or "failed"
 * when the sign-in itself broke, which offers it again. */
type Step = SignInVerdict | "checking" | "waiting" | "failed" | null;

/** Welcome's keys: the browser goes straight to the provider's own sign-in. */
const PROVIDERS: readonly (readonly [SignInProvider, string])[] = [
  ["google", "Google"],
  ["microsoft", "Microsoft"],
];

/** Which screen shows: Welcome, never signed in, with Get started where Atlas can run here or
 * with Google and Microsoft's keys; or signed out, of the user's own Atlas (Check again) or of
 * Esoteria's server (Sign in). */
type Shown = "welcome-get-started" | "welcome-sign-in" | "signed-out-self-hosted" | "signed-out";

function shownOf({
  never,
  canRunHere,
  selfHosted,
}: {
  never: boolean;
  canRunHere: boolean;
  selfHosted: boolean;
}): Shown {
  if (never) return canRunHere ? "welcome-get-started" : "welcome-sign-in";
  return selfHosted ? "signed-out-self-hosted" : "signed-out";
}

/** The line under the heading: what Atlas is on Welcome (and where it runs, when it can run
 * here), else why Atlas has stopped. */
function leadOf(shown: Shown): string {
  switch (shown) {
    case "welcome-get-started":
      return `Your sales agent. It runs on ${onLinux() ? "this computer" : `your ${computerWord()}`}, works through your mail, calendar and apps, and brings you what needs you.`;
    case "welcome-sign-in":
      return "Your sales agent. It works through your mail, calendar and apps, and brings you what needs you.";
    case "signed-out-self-hosted":
      return "Your Atlas didn't take this computer's key, so Atlas has stopped here. Run atlas setup where Atlas runs, then Check again. Nothing leaves meanwhile, and everything stays: your chats, what Atlas knows and your connections.";
    case "signed-out":
      return "Atlas's server didn't take this computer's sign-in, so Atlas has stopped here. Nothing leaves meanwhile, and everything stays: your chats, what Atlas knows and your connections.";
    default: {
      const _exhaustive: never = shown;
      return _exhaustive;
    }
  }
}

export function SignedOut() {
  useScreenMeta({ crumbs: [["Signed out"]] });
  const navigator = useNavigator();
  const reach = useReach();
  const never = useStore(reach.$reach) === "not-set-up";
  const selfHosted = useSelfHosted();
  const shown = shownOf({
    never,
    canRunHere: runsHere(window.atlas.platform) && window.atlas.selfHosting !== undefined,
    selfHosted,
  });
  const [step, setStep] = useState<Step>(null);
  // Its first key takes focus as the screen shows, not each time its keys are drawn anew.
  const [firstKey] = useState(focusOnShow);

  const check = async () => {
    setStep("checking");
    const verdict = await reach.checkNow().catch((): SignInVerdict => "unreachable");
    if (verdict === "signed-in") navigator.go(await landingPlace({ askLost: false }));
    else setStep(verdict);
  };

  const runHere = () => {
    void attempt(selfHosting().setUp());
    navigator.go("settingUpHere");
  };

  // A start or reopen main couldn't do leaves no browser to wait on: the try failed.
  const signIn = async (provider?: SignInProvider) => {
    setStep("waiting");
    const started = await attempt(window.atlas.signIn.start(provider));
    const outcome = started.ok ? started.value : "failed";
    if (outcome !== "signed-in") {
      setStep(outcome === "failed" ? "failed" : null);
      return;
    }
    const reopened = await attempt(window.atlas.signIn.reopen());
    if (!reopened.ok) setStep("failed");
  };

  return (
    <TakeoverFrame center>
      {never ? (
        <Orb size={128} />
      ) : (
        <span className="grid size-12 place-items-center rounded-[14px] bg-paper-3 text-ink-2">
          <Icon name={step === "checking" || step === "waiting" ? "clock" : "lock"} size="l" />
        </span>
      )}
      <h1 className="m-0 font-display text-page font-normal">
        {never ? "Welcome to Atlas" : "This computer is signed out."}
      </h1>
      <p className="m-0 max-w-[52ch] text-body text-ink-2">{leadOf(shown)}</p>
      {step === "checking" ? (
        <span className="chip chip-work">
          <Orb size={18} />
          <span className="working">Checking your sign-in</span>
        </span>
      ) : step === "waiting" ? (
        <div className="flex flex-col items-center gap-3">
          <span className="chip chip-work">
            <Orb size={18} />
            <span className="working">Finish signing in in your browser.</span>
          </span>
          <Button variant="quiet" onClick={() => void window.atlas.signIn.cancel()}>
            Cancel
          </Button>
        </div>
      ) : shown === "welcome-get-started" ? (
        <div className="flex w-full max-w-[340px] flex-col gap-2.5">
          <Button variant="primary" size="lg" ref={firstKey} onClick={runHere}>
            Get started
          </Button>
          <p className="m-0 text-faint text-ink-3">
            Free. Uses your Claude or ChatGPT plan, or an AI key.
          </p>
          <p className="m-0 mt-6 text-faint text-ink-3">
            Atlas already runs on another computer?{" "}
            <Button variant="link" onClick={() => navigator.go("connectElsewhere")}>
              Connect to it
            </Button>
          </p>
        </div>
      ) : shown === "welcome-sign-in" ? (
        <>
          <div className="flex w-full max-w-[340px] flex-col gap-2.5">
            {PROVIDERS.map(([provider, name], at) => {
              const primary = at === 0;
              return (
                <Button
                  key={provider}
                  variant={primary ? "primary" : "provider"}
                  size="lg"
                  ref={primary ? firstKey : undefined}
                  onClick={() => void signIn(provider)}
                >
                  {primary ? (
                    // The mark keeps its own white ground on the ink key.
                    <span className="grid size-6 flex-none place-items-center rounded-full bg-white [&_svg]:size-4">
                      <ProviderMark provider={provider} />
                    </span>
                  ) : (
                    <ProviderMark provider={provider} />
                  )}
                  Continue with {name}
                </Button>
              );
            })}
          </div>
          <p className="m-0 max-w-[46ch] text-faint text-ink-3">
            Use your work account. Signing in only tells Atlas who you are; nothing is connected
            yet.
          </p>
        </>
      ) : shown === "signed-out-self-hosted" ? (
        <Button variant="primary" ref={firstKey} onClick={() => void check()}>
          Check again
        </Button>
      ) : (
        <div className="flex gap-2">
          <Button variant="primary" ref={firstKey} onClick={() => void signIn()}>
            Sign in
          </Button>
          <Button variant="quiet" onClick={() => void check()}>
            Check again
          </Button>
        </div>
      )}
      {step === "signed-out" && (
        <output className="text-faint text-ink-3">
          {shown === "signed-out-self-hosted"
            ? "Still signed out. Run atlas setup, then Check again."
            : "Still signed out. Sign in to use Atlas here."}
        </output>
      )}
      {step === "failed" && (
        <output className="text-faint text-ink-3">
          Atlas couldn&apos;t sign this computer in. Try again.
        </output>
      )}
      {step === "unreachable" && (
        <p className="m-0 text-faint text-ink-3">
          <Icon name="globe" size="xs" className="mr-1 align-[-2px]" />
          Atlas hasn&apos;t answered yet. Check again when it&apos;s back.
        </p>
      )}
    </TakeoverFrame>
  );
}
