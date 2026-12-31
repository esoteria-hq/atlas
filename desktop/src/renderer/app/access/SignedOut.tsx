// Signed out and Welcome: the server refused this computer's sign-in, or it was never signed in
// (docs/adr/2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md).
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { selfHosting } from "../../api/self-hosting";
import { runsHere } from "../../../shared/self-hosting";
import { Icon, type IconName } from "../../components/icon";
import { GlassOrb, Orb } from "../../components/orb/Orb";
import { Plate } from "../../components/plate";
import { ProviderMark } from "../../components/provider-mark";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import type { NotForgotten, SignInProvider } from "../../../preload/bridge";
import type { SignInVerdict } from "../../api/sign-in";
import {
  atlasPlaceQuery,
  useEngineHere,
  useSelfHosted,
  useSignsInHere,
} from "../../api/self-hosted";
import { attempt } from "../../lib/attempt";
import { computerWord, deviceWord, onLinux } from "../../lib/platform";
import { ConnectByCode } from "../where-atlas-runs";
import { $notForgotten, $signingOut, forgetOnSignOut } from "../../store/sign-out";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { useScreenMeta } from "../shell/screen-meta";
import { landingPlace } from "../onboarding";
import { focusOnShow } from "../shell/keep-place";

type Step =
  | SignInVerdict
  | "checking"
  | "waiting"
  | "signing-in-here"
  | "here-unreachable"
  | "here-failed"
  | "failed"
  | null;

const PROVIDERS: readonly (readonly [SignInProvider, string])[] = [
  ["google", "Google"],
  ["microsoft", "Microsoft"],
];

const STAYS =
  "Nothing leaves meanwhile, and everything stays: your chats, what Atlas knows and your connections.";

const PART_WORDS: Readonly<Record<NotForgotten, string>> = {
  glances: "Glances not yet sent",
  meetings: "meeting recordings not yet sent",
  "browser storage": "drafts and saved copies of pages",
  "dictation settings": "dictation settings",
  log: "its log",
  "crash reports": "crash reports",
};

/** What a Sign out pressed here couldn't delete from this computer, with Try deleting again, which
 * opens Atlas again once a try deletes it all. */
function NotForgottenNote({ left }: { left: readonly NotForgotten[] }) {
  const [trying, setTrying] = useState(false);
  const tryAgain = async () => {
    setTrying(true);
    const still = await forgetOnSignOut();
    $notForgotten.set(still);
    if (!still.length) await attempt(window.atlas.signIn.reopen());
    setTrying(false);
  };
  const parts = new Intl.ListFormat("en", { style: "long", type: "conjunction" }).format(
    left.map((part) => PART_WORDS[part]),
  );
  return (
    <div className="flex flex-col items-center gap-2">
      <p role="alert" className="m-0 max-w-[52ch] text-body text-ink">
        You&apos;re signed out, but Atlas couldn&apos;t delete {parts} on this {deviceWord()}.
      </p>
      <Button variant="quiet" disabled={trying} onClick={() => void tryAgain()}>
        Try deleting again
      </Button>
    </div>
  );
}

/** What Check again says when the key is still refused. */
function stillOutOf(shown: Shown): string {
  switch (shown) {
    case "signed-out-here":
      return `Still signed out. Sign in on this ${deviceWord()} to use Atlas here.`;
    case "signed-out-elsewhere":
      return "Still signed out. Paste a new code from atlas connect to use Atlas here.";
    case "signed-out-self-hosted":
      return "Still signed out. Run atlas setup, then Check again.";
    case "signed-out":
    case "welcome-get-started":
    case "welcome-sign-in":
      return "Still signed out. Sign in to use Atlas here.";
    default: {
      const _exhaustive: never = shown;
      return _exhaustive;
    }
  }
}

/** Which screen shows: Welcome, never signed in, with Get started where Atlas can run here or
 * with Google and Microsoft's keys; or signed out: of the Atlas this computer's installer set up
 * (Sign in on this computer), of the user's Atlas on another computer (its connect code), of
 * another Atlas of the user's (atlas setup, then Check again), or of Esoteria's server (Sign
 * in). */
type Shown =
  | "welcome-get-started"
  | "welcome-sign-in"
  | "signed-out-here"
  | "signed-out-elsewhere"
  | "signed-out-self-hosted"
  | "signed-out";

function shownOf({
  never,
  canRunHere,
  selfHosted,
  signsInHere,
  engineHere,
}: {
  never: boolean;
  canRunHere: boolean;
  selfHosted: boolean;
  signsInHere: boolean;
  engineHere: boolean | undefined;
}): Shown {
  if (never) return canRunHere ? "welcome-get-started" : "welcome-sign-in";
  if (!selfHosted) return "signed-out";
  if (signsInHere) return "signed-out-here";
  return engineHere === false ? "signed-out-elsewhere" : "signed-out-self-hosted";
}

/** The line under the heading: what Atlas is on Welcome (and where it runs, when it can run
 * here), else why Atlas has stopped; `elsewhere`, the computer the user's Atlas runs on. */
function leadOf(shown: Shown, elsewhere: string): string {
  switch (shown) {
    case "welcome-get-started":
      return `Your AI agent. It runs on ${onLinux() ? "this computer" : `your ${computerWord()}`}, works through your mail, calendar and apps, and brings you what needs you.`;
    case "welcome-sign-in":
      return "Your AI agent. It works through your mail, calendar and apps, and brings you what needs you.";
    case "signed-out-here":
      return `Your Atlas on this ${deviceWord()} doesn't take this app's key any more, so Atlas has stopped here. ${STAYS}`;
    case "signed-out-elsewhere":
      return `The Atlas on ${elsewhere} doesn't take this ${deviceWord()}'s key any more, so Atlas has stopped here. On ${elsewhere}, run atlas connect and paste its code below. ${STAYS}`;
    case "signed-out-self-hosted":
      return `Your Atlas didn't take this computer's key, so Atlas has stopped here. Run atlas setup where Atlas runs, then Check again. ${STAYS}`;
    case "signed-out":
      return `Atlas's server didn't take this computer's sign-in, so Atlas has stopped here. ${STAYS}`;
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
  const canRunHere = runsHere(window.atlas.platform) && window.atlas.selfHosting !== undefined;
  const engineHere = useEngineHere();
  const signsInHere = useSignsInHere(selfHosted);
  const place = useQuery({ ...atlasPlaceQuery(), enabled: selfHosted && engineHere === false });
  const shown = shownOf({
    never,
    canRunHere,
    selfHosted,
    signsInHere: signsInHere ?? engineHere === true,
    engineHere,
  });
  const elsewhere =
    (place.data?.on === "another-computer" && place.data.computer) || "the other computer";
  const signingOut = useStore($signingOut);
  const notForgotten = useStore($notForgotten);
  const [step, setStep] = useState<Step>(null);
  const [cloudSignIn, setCloudSignIn] = useState(false);
  const [firstKey] = useState(focusOnShow);
  const canSwitchToCloud =
    (shown === "welcome-get-started" || shown === "signed-out-here") && canRunHere;
  const activeShown: Shown = canSwitchToCloud && cloudSignIn ? "welcome-sign-in" : shown;

  const signInHere = async () => {
    setStep("signing-in-here");
    const signed = await attempt(selfHosting().signInHere());
    const outcome = signed.ok ? signed.value : "failed";
    if (outcome !== "signed-in") {
      setStep(outcome === "unreachable" ? "here-unreachable" : "here-failed");
      return;
    }
    const reopened = await attempt(window.atlas.signIn.reopen());
    if (!reopened.ok) setStep("failed");
  };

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
        <GlassOrb size={128} />
      ) : (
        // The dark tile: this is what waits on the user.
        <Plate
          icon={
            step === "checking" || step === "waiting" || step === "signing-in-here"
              ? "clock"
              : "lock"
          }
          size="xl"
          tone="ink"
        />
      )}
      <h1 className="m-0 font-display text-page font-normal">
        {cloudSignIn && canSwitchToCloud
          ? "Sign in to Atlas Cloud"
          : never
            ? "Welcome to Atlas"
            : "This computer is signed out."}
      </h1>
      <p className="m-0 max-w-[52ch] text-body text-ink-2">{leadOf(activeShown, elsewhere)}</p>
      {notForgotten.length > 0 && <NotForgottenNote left={notForgotten} />}
      {step === "checking" || step === "signing-in-here" ? (
        <span className="chip chip-work">
          <Orb size={18} />
          <span className="working">
            {step === "checking" ? "Checking your sign-in" : `Signing in on this ${deviceWord()}`}
          </span>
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
      ) : activeShown === "welcome-get-started" ? (
        <>
          <div className="flex w-full max-w-[340px] flex-col gap-2.5">
            <Button variant="primary" size="lg" ref={firstKey} onClick={runHere}>
              Get started
            </Button>
            <p className="m-0 text-faint text-ink-3">
              Free. Uses your Claude or ChatGPT plan, or an AI key.
            </p>
          </div>
          <OtherPlaces
            onCloud={() => setCloudSignIn(true)}
            onElsewhere={() => navigator.go("connectElsewhere")}
          />
        </>
      ) : activeShown === "welcome-sign-in" ? (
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
          {canRunHere && (
            <Button
              variant="quiet"
              onClick={() => {
                setStep(null);
                setCloudSignIn(false);
              }}
            >
              Back
            </Button>
          )}
        </>
      ) : activeShown === "signed-out-here" ? (
        <div className="flex flex-col items-center gap-4">
          <div className="flex gap-2">
            <Button
              variant="primary"
              ref={firstKey}
              disabled={signingOut}
              onClick={() => void signInHere()}
            >
              Sign in on this {deviceWord()}
            </Button>
            <Button variant="quiet" onClick={() => void check()}>
              Check again
            </Button>
          </div>
          <OtherPlaces
            onCloud={canRunHere ? () => setCloudSignIn(true) : undefined}
            onElsewhere={() => navigator.go("connectElsewhere")}
          />
        </div>
      ) : activeShown === "signed-out-elsewhere" ? (
        <div className="flex w-full max-w-[460px] flex-col items-center gap-3">
          <ConnectByCode takesFocus className="w-full" />
          <Button variant="quiet" onClick={() => void check()}>
            Check again
          </Button>
        </div>
      ) : activeShown === "signed-out-self-hosted" ? (
        <div className="flex flex-col items-center gap-3">
          <div className="flex flex-wrap justify-center gap-2">
            <Button variant="primary" ref={firstKey} onClick={() => void check()}>
              Check again
            </Button>
            <Button variant="quiet" onClick={() => navigator.go("connectElsewhere")}>
              Connect with a new code
            </Button>
          </div>
          {canRunHere && (
            <Button variant="link" onClick={runHere}>
              Set up Atlas on this {onLinux() ? "computer" : computerWord()} instead
            </Button>
          )}
        </div>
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
        <output className="text-faint text-ink-3">{stillOutOf(shown)}</output>
      )}
      {step === "here-failed" && (
        <output className="text-faint text-ink-3">
          Atlas couldn&apos;t sign this {deviceWord()} in here. Run atlas setup on this{" "}
          {deviceWord()}, then Check again.
        </output>
      )}
      {step === "here-unreachable" && (
        <output className="text-faint text-ink-3">
          Atlas on this {deviceWord()} hasn&apos;t answered yet. Try again in a moment.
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

/** The other places Atlas can run, each a leaf to press: the cloud, or a computer it is on. */
function OtherPlaces({
  onCloud,
  onElsewhere,
}: {
  onCloud: (() => void) | undefined;
  onElsewhere: () => void;
}) {
  const places: readonly (readonly [IconName, string, (() => void) | undefined])[] = [
    ["globe", "Sign in to Atlas Cloud", onCloud],
    ["computer", "Connect to another computer", onElsewhere],
  ];
  return (
    <div className="mt-2 flex w-full max-w-[560px] flex-wrap justify-center gap-3">
      {places.map(
        ([icon, words, go]) =>
          go && (
            <button
              key={words}
              type="button"
              data-raw="card"
              onClick={go}
              className="leaf group flex min-w-[240px] flex-1 items-center gap-3 rounded-paper-2 p-2.5 text-left text-meta font-medium text-ink"
            >
              <Plate icon={icon} size="m" />
              {words}
            </button>
          ),
      )}
    </div>
  );
}
