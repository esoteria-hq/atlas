// What the rep must know on every page (old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx
// and health-line.tsx; old Atlas ADR-865 and ADR-915): an ink banner while Atlas is being checked,
// is reconnecting or offline, "Atlas is back." once it answers again, and a line when a renewal's payment failed
// (the health line, naming the one thing most in need of fixing, is the top bar's: TopBar.tsx
// `BarLine`, R58). On the website's Home, Get the Mac app once one is
// published, until the rep puts it away (kept in this browser). When the server refuses this computer's sign-in, or it
// was never signed in, Signed out takes the window (old Atlas ADR-623); when the Account's Plan
// stops Atlas, the Plan's screen does.
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef } from "react";
import { useEngine } from "../../api/engine-context";
import { forgetPageCopy } from "../../api/page-copy";
import { useAccountView, usePlan } from "../../api/plan";
import { MAC_APP_GIVES, macAppToOffer } from "../../components/needs-the-app";
import { onTheWeb } from "../../lib/platform";
import { Icon, type IconName } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { forgetUnsent } from "../../store/unsent";
import { useMacAppLineDismissed } from "../../store/dismissed-lines";
import { landingPlace } from "../onboarding/landing";
import { isPlanVerdict } from "../../../shared/sign-in-verdict";

export function Banners() {
  return (
    <>
      <PaymentLine />
      {onTheWeb() && <MacAppLine />}
    </>
  );
}

/** On the website's Home: Get the Mac app, once one is published, until it's dismissed. */
function MacAppLine() {
  const page = macAppToOffer(useAccountView().data);
  const home = useStore(useNavigator().$nav).section === "home";
  const { dismissed, dismiss } = useMacAppLineDismissed();
  if (!page || !home || dismissed) return null;
  return (
    <Banner
      name="Get the Mac app"
      icon="computer"
      quiet
      act={
        <span className="ml-auto flex flex-none items-center gap-2">
          <a href={page} className="text-meta font-medium text-ink underline">
            Download for Mac
          </a>
          <Button size="sm" variant="quiet" onClick={dismiss}>
            Not now
          </Button>
        </span>
      }
    >
      <b className="font-medium text-ink">Get the Mac app.</b> {MAC_APP_GIVES}
    </Banner>
  );
}

/** A renewal whose payment failed: Atlas works a few days more while the card is updated, which
 * Settings' Billing opens Stripe to do. */
function PaymentLine() {
  const navigator = useNavigator();
  if (!usePlan().data?.payment_failed) return null;
  return (
    <Banner
      name="Payment failed"
      icon="info"
      quiet
      act={
        <Button
          size="sm"
          variant="quiet"
          className="ml-auto flex-none"
          onClick={() => navigator.go("settings", { tab: "billing" })}
        >
          Update card
        </Button>
      }
    >
      <b className="font-medium text-ink">Your payment didn&apos;t go through.</b> Update your card
      to keep Atlas running.
    </Banner>
  );
}

function Banner({
  name,
  icon,
  act,
  quiet = false,
  children,
}: {
  name: string;
  icon: IconName;
  /** Something to fix, not Atlas out of reach: a quiet line, not an ink bar. */
  quiet?: boolean;
  /** Its one key, at the end. */
  act?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div
      role="status"
      aria-label={name}
      className={
        quiet
          ? "flex min-h-11 items-center gap-2.5 border-b border-hair-2 bg-paper-3/60 px-4 py-1.5 text-meta text-ink-2"
          : "flex min-h-10 items-center gap-2.5 bg-ink px-4 py-2 text-meta text-paper-2"
      }
    >
      <Icon name={icon} size="s" />
      <span>{children}</span>
      {act}
    </div>
  );
}

/** Where reaching Atlas takes the window, whatever page it is on, a takeover included: Signed out
 * when the server refuses this computer's sign-in or it was never signed in; the Plan's screen
 * when the Plan stops Atlas or a new Atlas is still being set up (but onboarding, on a computer
 * that hasn't finished it, while Atlas is being set up: its permissions need no server, so the
 * wait is spent on them); back where the window belongs
 * (onboarding, if it isn't finished, else Home)
 * when it takes it again, and "Atlas is back." once after Atlas was
 * offline or signed out. Every read that failed reads again whenever Atlas answers, the first
 * time too, and again when this window's own socket opens: a read the engine serves fails while
 * its socket is still opening, which it may be after main's own socket reached Atlas. */
export function useReachChanges() {
  const navigator = useNavigator();
  const queries = useQueryClient();
  const engine = useEngine();
  const reaching = useReach();
  const reach = useStore(reaching.$reach);
  const wasOut = useRef(false);
  useEffect(
    () =>
      engine.onState((state) => {
        if (state === "open")
          void queries.refetchQueries({ predicate: (query) => query.state.status === "error" });
      }),
    [engine, queries],
  );
  useEffect(() => {
    if (reach === "signed-out" || reach === "not-set-up") {
      // A computer never set up wasn't reaching Atlas before: reaching the engine its first launch
      // set up isn't Atlas being back.
      wasOut.current = reach === "signed-out";
      // Signed out elsewhere: the user's pages and unsent drafts leave this computer as they do at
      // Sign out.
      void forgetPageCopy();
      void forgetUnsent();
      navigator.go("signedOut");
    } else if (reach === "setting-up" && !onTheWeb()) {
      let live = true;
      void window.atlas.onboarding
        .isFinished()
        .catch(() => true)
        .then((finished) => {
          if (live) navigator.go(finished ? "plan" : "onboarding");
        });
      return () => {
        live = false;
      };
    } else if (isPlanVerdict(reach)) {
      navigator.go("plan");
    } else if (reach === "offline") {
      wasOut.current = true;
    } else if (reach === "open") {
      if (wasOut.current) toast("Atlas is back.", { slot: "atlas-back" });
      void queries.refetchQueries({ predicate: (query) => query.state.status === "error" });
      wasOut.current = false;
      if (["signedOut", "plan"].includes(navigator.$nav.get().section)) {
        void landingPlace({ askLost: false }).then((place) => navigator.go(place));
      }
    }
  }, [reach, navigator, queries]);
}
