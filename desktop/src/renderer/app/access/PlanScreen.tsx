// The Plan (docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md): signed
// in, but the Account's Plan stops Atlas, so it takes the window as Signed out does. The window
// moves on by itself when the server says Atlas works (see useReachChanges).
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  isPlanVerdict,
  type PlanVerdict,
  type SignInVerdict,
} from "../../../shared/sign-in-verdict";
import { ACCOUNT_KEY, dayOf, PLAN_KEY, useAccountView, usePlan } from "../../api/plan";
import { Icon, type IconName } from "../../components/icon";
import { GlassOrb } from "../../components/orb/Orb";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { computerWord, onTheWeb } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useOffline, useReach } from "../../store/reach";
import { useScreenMeta } from "../shell/screen-meta";
import { landingPlace } from "../onboarding";
import { focusOnShow } from "../shell/keep-place";
import { Plate } from "../../components/plate";
import { Progress } from "../../components/progress";
import { OffNote, SignOut } from "../settings";

interface Words {
  /** The tile over the title; none where Atlas's orb stands there (starting, setting up). */
  icon?: IconName;
  title: string;
  body: string;
  /** Its main key, which opens the Plan's page (or, with `starts`, begins paying); none while
   * Atlas is being built. */
  act?: string;
  /** Start your Atlas: its key begins paying rather than opening the Plan's page. */
  starts?: boolean;
}

const gives = () => [
  "Your own private Atlas, working through your mail, calendar and apps",
  `Atlas in your browser and the app on your ${computerWord()}`,
  "Nothing goes out unless you ask or your rules allow it",
];

function words(state: PlanVerdict, keptUntil: number | null, endedAt: number | null): Words {
  switch (state) {
    case "setting-up":
      return {
        title: "Setting up your Atlas",
        body: "About a minute. Atlas opens by itself when it's ready.",
      };
    case "full":
      return {
        icon: "clock",
        title: "Atlas is at capacity",
        body: "There's no room for another Atlas right now. We'll email you as soon as there is; nothing has been charged.",
        act: "See your plan",
      };
    case "locked":
      return {
        icon: "lock",
        title: endedAt ? `Your plan ended on ${dayOf(endedAt)}` : "Your plan ended",
        body: `Atlas is paused. Your data is kept${keptUntil ? ` until ${dayOf(keptUntil)}` : ""}; restart your plan before then and everything is as you left it.`,
        act: "Restart your plan",
      };
    case "no-plan":
      return {
        title: "Start your Atlas",
        body: "One plan with everything. Cancel any time.",
        act: "Continue to payment",
        starts: true,
      };
  }
}

type StepAt = "done" | "now";

/** What Check again found, said under the keys; null while the window moves on by itself. */
function checkedWords(verdict: SignInVerdict): string | null {
  switch (verdict) {
    case "unreachable":
      return "Atlas couldn't be reached, so your plan wasn't checked. Try again in a moment.";
    case "locked":
      return "Atlas checked, and this account's plan is still ended.";
    case "no-plan":
      return "Atlas checked, and this account has no plan yet.";
    case "full":
      return "Atlas checked, and there's still no room.";
    case "setting-up":
      return "Atlas checked, and yours is still being set up.";
    case "signed-in":
    case "signed-out":
    case "not-set-up":
      return null;
  }
}

/** Who the app is signed in as, and the way out of it, in the frame's foot so no window is too
 * short for them. The website keeps a sign-in of its own, so a Plan there can be another account's
 * (`mayBeAnother`). */
function SignedInAs({ mayBeAnother }: { mayBeAnother: boolean }) {
  const account = useAccountView();
  const email = account.data?.email;
  const offline = useOffline();
  return (
    <div className="flex w-full items-center justify-between gap-6 text-meta text-ink-3">
      <div className="flex min-w-0 flex-col gap-0.5">
        {email ? (
          <span>
            Signed in as <b className="font-medium break-all text-ink">{email}</b>
          </span>
        ) : (
          account.isError && <span>Atlas couldn&apos;t read which account this is.</span>
        )}
        {offline ? (
          <OffNote waits="Signing out waits" />
        ) : (
          mayBeAnother && (
            <>
              <span>Wrong account? Your plan may be on the one the website uses.</span>
              <span>Sign out, then sign in with that one.</span>
            </>
          )
        )}
      </div>
      <SignOut planStopped />
    </div>
  );
}

/** Setting up: a line that moves without claiming how far along it is, then where the user is.
 * Nothing comes after it but Atlas: a computer that still has permissions to ask for shows
 * onboarding while Atlas is built (`useReachChanges`). */
function SettingUp({ paid }: { paid: boolean }) {
  const steps: [StepAt, string][] = [["now", "Building your private Atlas"]];
  // A Free plan is built too, and a Plan not read yet says nothing about paying.
  if (paid) steps.unshift(["done", "Payment received"]);
  return (
    <>
      <div role="progressbar" aria-label="Setting up" className="w-[180px] flex-none">
        <Progress />
      </div>
      <ol
        aria-label="Where you are"
        className="m-0 flex list-none flex-col gap-2 p-0 text-left text-meta text-ink-3"
      >
        {steps.map(([at, line]) => (
          <li
            key={line}
            aria-current={at === "now" ? "step" : undefined}
            className={cn(
              "flex items-center gap-2.5",
              at === "done" && "text-ink-2",
              at === "now" && "font-medium text-ink",
            )}
          >
            <span
              aria-hidden="true"
              className={cn(
                "grid size-[18px] flex-none place-items-center rounded-full",
                at === "done" && "bg-done-soft text-done",
                at === "now" && "bg-ink",
              )}
            >
              {at === "done" && <Icon name="check" size="xs" />}
              {at === "now" && <i className="block size-1.5 rounded-full bg-paper-2" />}
            </span>
            {line}
          </li>
        ))}
      </ol>
    </>
  );
}

function Price({ price }: { price: string }) {
  return (
    <div className="flex w-full max-w-[480px] flex-col gap-2.5 rounded-paper-2 bg-paper-2 px-5 py-4 [@media(max-height:674px)]:py-3 text-left shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <span className="font-display text-[1.75rem] leading-none text-ink">{price}</span>
      <ul
        aria-label="What you get"
        className="m-0 flex list-none flex-col gap-1.5 p-0 text-meta text-ink-2"
      >
        {gives().map((line) => (
          <li key={line} className="flex items-start gap-2">
            <Icon name="check" size="s" className="mt-0.5 flex-none text-done" />
            {line}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function PlanScreen() {
  useScreenMeta({ crumbs: [["Your plan"]] });
  const navigator = useNavigator();
  const reach = useReach();
  const queries = useQueryClient();
  const now = useStore(reach.$reach);
  const plan = usePlan().data;
  const [checking, setChecking] = useState(false);
  const [checked, setChecked] = useState<{ of: PlanVerdict; words: string | null } | null>(null);
  // Out of reach says nothing about the Plan, so the screen keeps the server's last word on it.
  const [state, setState] = useState<PlanVerdict>(() => (isPlanVerdict(now) ? now : "no-plan"));
  if (isPlanVerdict(now) && now !== state) setState(now);
  // Its key takes focus as the screen shows, not each time it is drawn anew.
  const [firstKey] = useState(focusOnShow);
  const shown = words(state, plan?.kept_until ?? null, plan?.ended_at ?? null);
  // Start your Atlas where this server takes no payment: no key to press. A price Stripe hasn't
  // given yet (or a Plan still being read) keeps the key: the Plan's start says what it can.
  const unpriced = shown.starts && plan?.can_pay === false;
  // Paying has a key of its own to lead; checking again is then a line under it.
  const pays = shown.starts && !unpriced;

  const check = async () => {
    setChecking(true);
    setChecked(null);
    const verdict = await reach.checkNow();
    if (verdict !== "unreachable")
      await Promise.all([
        queries.invalidateQueries({ queryKey: PLAN_KEY }),
        queries.invalidateQueries({ queryKey: ACCOUNT_KEY }),
      ]);
    setChecking(false);
    setChecked({ of: isPlanVerdict(verdict) ? verdict : state, words: checkedWords(verdict) });
    if (verdict === "signed-in") navigator.go(await landingPlace({ askLost: false }));
  };

  return (
    <TakeoverFrame
      center
      foot={<SignedInAs mayBeAnother={state !== "setting-up" && !onTheWeb()} />}
    >
      {shown.icon ? (
        // At capacity there is nothing to do but wait.
        <Plate icon={shown.icon} size="l" tone={state === "full" ? "paper" : "ink"} />
      ) : shown.starts ? (
        // The shortest window keeps its room for the price and the key.
        <span className="flex [@media(max-height:674px)]:hidden">
          <GlassOrb size={72} />
        </span>
      ) : (
        <GlassOrb size={104} state="working" />
      )}
      <h1 className="m-0 font-display text-page font-normal text-balance">{shown.title}</h1>
      <p className="m-0 max-w-[52ch] text-body text-ink-2">{shown.body}</p>
      {shown.starts && plan?.price && <Price price={plan.price} />}
      {unpriced && (
        <p className="m-0 text-meta text-ink-3">Paying for Atlas isn&apos;t set up yet.</p>
      )}
      {!shown.act && <SettingUp paid={plan?.kind === "paid"} />}
      <div className={cn("flex gap-2", pays && "flex-col items-center gap-3")}>
        {shown.act && !unpriced && (
          <Button
            variant="primary"
            ref={firstKey}
            onClick={() =>
              void (shown.starts
                ? window.atlas.account.startPlan()
                : window.atlas.account.openPlan())
            }
          >
            {shown.act}
          </Button>
        )}
        {pays ? (
          <p className="m-0 text-meta text-ink-3">
            <Button variant="link" disabled={checking} onClick={() => void check()}>
              Already paid? Check again
            </Button>
          </p>
        ) : (
          <Button variant="quiet" disabled={checking} onClick={() => void check()}>
            Check again
          </Button>
        )}
      </div>
      {checked?.words && checked.of === state && (
        <output
          ref={(said) => said?.scrollIntoView?.({ block: "nearest" })}
          className="scroll-mb-4 text-meta text-ink-2"
        >
          {checked.words}
        </output>
      )}
    </TakeoverFrame>
  );
}
