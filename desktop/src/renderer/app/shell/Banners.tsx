// The banners every page shows while Atlas is out of reach (with why, when Atlas on this computer
// didn't start), back, or its renewal's payment failed.
// Ported from old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx and health-line.tsx.
import { useStore } from "@nanostores/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef } from "react";
import { useEngine } from "../../api/engine-context";
import { useAccountView, usePlan } from "../../api/plan";
import { selfHosting } from "../../api/self-hosting";
import { MAC_APP_GIVES, macAppToOffer } from "../../components/needs-the-app";
import { attempt } from "../../lib/attempt";
import { computerWord, onTheWeb } from "../../lib/platform";
import { Icon, type IconName } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { useOutOfReach, useOutOfReachSince, useReach } from "../../store/reach";
import { ENGINE_UPDATE_KEY, useEngineUpdate } from "../../store/self-hosting";
import { forgetTyped } from "../../store/sign-out";
import { useMacAppLineDismissed } from "../../store/dismissed-lines";
import { updateFailureOf } from "../first-launch";
import { landingPlace } from "../onboarding/landing";
import type { EngineUpdate } from "../../../shared/self-hosting";
import { isPlanVerdict } from "../../../shared/sign-in-verdict";

export function Banners() {
  return (
    <>
      <EngineUpdateFailedLine />
      <CantStartLine />
      <PaymentLine />
      {onTheWeb() && <MacAppLine />}
    </>
  );
}

function EngineUpdateFailedLine() {
  const update = useEngineUpdate();
  const computer = computerWord();
  if (update.phase !== "failed") return null;
  return (
    <Banner
      role="alert"
      name="Atlas update failed"
      icon="alert"
      act={
        <span className="ml-auto flex flex-none items-center gap-2">
          <Button
            size="sm"
            variant="quiet"
            onClick={() => void attempt(selfHosting().skipEngineUpdate())}
          >
            Not now
          </Button>
          <Button
            size="sm"
            variant="primary"
            onClick={() => void attempt(selfHosting().updateEngineAgain())}
          >
            Try again
          </Button>
        </span>
      }
    >
      {updateFailureOf(update, computer)}
    </Banner>
  );
}

/** How often the window reads the words again while Atlas can't be reached: a file on this
 * computer, so a read costs nothing that matters. */
const CANT_START_EVERY = 5_000;

/** Atlas on this computer stopped as it started and left why (an engine without its profile's
 * Vault key, main/engine-cant-start.ts): its words, over every page, while Atlas can't be reached,
 * since they say what fixes it and Reconnecting doesn't. Asked again as the reach moves and every
 * few seconds while out, since an engine started again while the window stays Offline may leave
 * new words or take them away, and never kept for a later drop. Words left before the window last
 * reached Atlas aren't this drop's: a hand-run engine's, beside the one the window reaches. */
function CantStartLine() {
  const reach = useStore(useReach().$reach);
  const lastReached = useOutOfReachSince();
  const out = useOutOfReach();
  const enginePhase = useEngineUpdate().phase;
  const updating = enginePhase === "running" || enginePhase === "updated";
  const note = useQuery({
    queryKey: ["engine-cant-start", reach],
    queryFn: () => window.atlas.reach.cantStart().catch(() => null),
    enabled: out && !updating,
    refetchInterval: CANT_START_EVERY,
    gcTime: 0,
  }).data;
  if (updating || !out || !note || (lastReached !== null && note.at < lastReached)) return null;
  return (
    <Banner name="Atlas didn't start" icon="alert">
      {note.said}
    </Banner>
  );
}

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
  role = "status",
  children,
}: {
  name: string;
  icon: IconName;
  quiet?: boolean;
  role?: "status" | "alert";
  act?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div
      role={role}
      aria-label={name}
      className={
        quiet
          ? "flex min-h-11 items-center gap-2.5 border-b border-hair-2 bg-paper-2 px-4 py-1.5 text-meta text-ink-2"
          : "flex min-h-10 items-center gap-2.5 border-b border-hair-2 bg-paper-2 px-4 py-2 text-meta text-ink"
      }
    >
      {quiet ? (
        <Icon name={icon} size="s" className="flex-none text-ink-3" />
      ) : (
        <span aria-hidden="true" className="size-2 flex-none rounded-full bg-save" />
      )}
      <span className="min-w-0 flex-1">{children}</span>
      {act}
    </div>
  );
}

export function useReachChanges() {
  const navigator = useNavigator();
  const queries = useQueryClient();
  const engine = useEngine();
  const reaching = useReach();
  const reach = useStore(reaching.$reach);
  useEngineUpdate();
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
      wasOut.current = reach === "signed-out";
      void forgetTyped();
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
      const enginePhase = queries.getQueryData<EngineUpdate>(ENGINE_UPDATE_KEY)?.phase;
      if (enginePhase !== "checking" && enginePhase !== "running" && enginePhase !== "updated") {
        wasOut.current = true;
      }
    } else if (reach === "open") {
      if (wasOut.current) toast("Atlas is back.", { slot: "atlas-back" });
      void queries.refetchQueries({ predicate: (query) => query.state.status === "error" });
      wasOut.current = false;
      if (["signedOut", "plan"].includes(navigator.$nav.get().section)) {
        void landingPlace({ askLost: false }).then((place) => navigator.go(place));
      }
    }
    return undefined;
  }, [reach, navigator, queries]);
}
