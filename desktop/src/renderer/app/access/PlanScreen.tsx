// The Plan (docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md): signed
// in, but the Account's Plan stops Atlas, so it takes the window as Signed out does. Start your
// Atlas (the orb, its price and what it gives, then Continue to payment:
// window.atlas.account.startPlan, Stripe's checkout), Atlas at capacity, Your plan ended (its data
// kept until a date) and Setting up your Atlas (the orb working, a progress line and where the
// user is), which opens Atlas by itself once it's built. The window moves on by itself when the
// server says Atlas works (see useReachChanges), and Check again asks at once.
import { useStore } from "@nanostores/react";
import { useState } from "react";
import { dayOf, usePlan } from "../../api/plan";
import { Icon, type IconName } from "../../components/icon";
import { Orb } from "../../components/orb/Orb";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { computerWord } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { useScreenMeta } from "../shell/screen-meta";
import { landingPlace } from "../onboarding";
import { focusOnShow } from "../shell/keep-place";

interface Words {
  /** The tile over the title; none where Atlas's orb stands there (starting, setting up). */
  icon?: IconName;
  title: string;
  body: string;
  /** Its one key, which opens the Plan's page (or, with `starts`, begins paying); none while
   * Atlas is being built. */
  act?: string;
  /** Start your Atlas: its key begins paying rather than opening the Plan's page. */
  starts?: boolean;
}

/** What a Plan gives, under its price on Start your Atlas, the app named by the user's computer. */
const gives = () => [
  "Your own private Atlas, working through your mail, calendar and apps",
  `Atlas in your browser and the app on your ${computerWord()}`,
  "Nothing goes out unless you ask or your rules allow it",
];

function words(state: string, keptUntil: number | null, endedAt: number | null): Words {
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
    default:
      return {
        title: "Start your Atlas",
        body: "One plan with everything. Cancel any time.",
        act: "Continue to payment",
        starts: true,
      };
  }
}

type StepAt = "done" | "now";

/** Setting up: a line that moves without claiming how far along it is, then where the user is.
 * Nothing comes after it but Atlas: a computer that still has permissions to ask for shows
 * onboarding while Atlas is built (`useReachChanges`). */
function SettingUp({ paid }: { paid: boolean }) {
  const steps: [StepAt, string][] = [["now", "Building your private Atlas"]];
  // A Free plan is built too, and a Plan not read yet says nothing about paying.
  if (paid) steps.unshift(["done", "Payment received"]);
  return (
    <>
      <div
        role="progressbar"
        aria-label="Setting up"
        className="relative h-[3px] w-[180px] flex-none overflow-hidden rounded-full bg-hair"
      >
        <span className="absolute inset-y-0 left-0 w-[35%] rounded-full bg-ink motion-safe:animate-progress-slide motion-reduce:left-[20%]" />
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

/** Start your Atlas: the price over what a Plan gives, each line ticked. */
function Price({ price }: { price: string }) {
  return (
    <div className="flex w-full max-w-[420px] flex-col gap-2.5 rounded-paper-2 bg-paper-2 px-5 py-4 text-left shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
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
  const state = useStore(reach.$reach);
  const plan = usePlan().data;
  const [checking, setChecking] = useState(false);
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
    const verdict = await reach.checkNow();
    setChecking(false);
    if (verdict === "signed-in") navigator.go(await landingPlace({ askLost: false }));
  };

  return (
    <TakeoverFrame center>
      {shown.icon ? (
        <span className="grid size-12 place-items-center rounded-[14px] bg-paper-3 text-ink-2">
          <Icon name={shown.icon} size="l" />
        </span>
      ) : shown.starts ? (
        <Orb size={72} />
      ) : (
        <Orb size={104} state="working" />
      )}
      <h1 className="m-0 font-display text-page font-normal">{shown.title}</h1>
      <p className="m-0 max-w-[52ch] text-body text-ink-2">{shown.body}</p>
      {shown.starts && plan?.price && <Price price={plan.price} />}
      {unpriced && (
        <p className="m-0 text-meta text-ink-3">Paying for Atlas isn&apos;t set up yet.</p>
      )}
      {!shown.act ? (
        <SettingUp paid={plan?.kind === "paid"} />
      ) : (
        <div className={cn("flex gap-2", pays && "flex-col items-center gap-3")}>
          {!unpriced && (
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
      )}
    </TakeoverFrame>
  );
}
