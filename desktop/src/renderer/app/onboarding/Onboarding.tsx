// Onboarding, a takeover: Which AI and the mail on a Self-hosted Atlas, then this computer's
// permissions (docs/adr/2026-11-05-onboarding-connects-nothing.md,
// docs/adr/2026-11-13-onboarding-asks-for-folders-and-requires-four.md).
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useConnectorsApi } from "../../api/engine-connectors";
import { useEngine } from "../../api/engine-context";
import { connectorsQuery } from "../../api/connectors";
import { modelKeyQuery } from "../../api/model-key";
import { selfHostedQuery } from "../../api/self-hosted";
import { ChooseAi } from "../first-launch";
import { Orb } from "../../components/orb/Orb";
import { TakeoverFoot, TakeoverFrame } from "../../components/takeover";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { composeKeyOf } from "../../lib/compose-key";
import { asksOnlyTheMic, onLinux, onTheWeb } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { isPlanVerdict } from "../../../shared/sign-in-verdict";
import { useScreenMeta } from "../shell/screen-meta";
import { ConnectMailAndCalendar } from "./ConnectMailAndCalendar";
import { ComputerControl, useComputerControl } from "./ComputerControl";
import { GrantRows, useGrantChecklist } from "./GrantChecklist";
import { onboardingRows, readyToGoOn } from "./grant-rows";
import { OnboardingProgress } from "./OnboardingProgress";
import { hasMailOffers, onboardingPageProgress, onboardingStep, type PageProgress } from "./steps";
import { after } from "../../lib/timers";

const TOAST_AFTER_HOME_DRAWS_MS = 400;

const SERVER_ANSWERED_BADLY = "Atlas's server answered badly. Give it a moment and try again.";

function talkKey(): string {
  const key = composeKeyOf(window.atlas.keys.now());
  return `${key.how} ${key.name}`;
}

export function Onboarding() {
  useScreenMeta({ crumbs: [["Welcome"]] });
  const navigator = useNavigator();
  const reach = useReach();
  const [finishing, setFinishing] = useState(false);
  const [unfinished, setUnfinished] = useState(false);
  useEffect(() => {
    const title = document.querySelector("h1[tabindex]");
    if (title instanceof HTMLElement) title.focus({ preventScroll: true });
  }, []);

  const finish = (grantsReady = true) => {
    if (finishing) return;
    setFinishing(true);
    setUnfinished(false);
    void window.atlas.onboarding.finish().then(
      () => {
        if (isPlanVerdict(reach.$reach.get())) return navigator.go("plan");
        navigator.go("home");
        const hold =
          onTheWeb() || onLinux() || !grantsReady
            ? "Welcome in. Ask Atlas anything here."
            : `Welcome in. ${talkKey()} in any app and ask about what's on your screen.`;
        after(TOAST_AFTER_HOME_DRAWS_MS, () => toast(hold));
      },
      () => {
        setFinishing(false);
        setUnfinished(true);
      },
    );
  };

  return <OnThisComputer onFinish={finish} finishing={finishing} unfinished={unfinished} />;
}

function OnThisComputer(props: Omit<Parameters<typeof LetAtlasIn>[0], "progress">) {
  const engine = useEngine();
  const connectorsSource = useConnectorsApi();
  const [pastMail, setPastMail] = useState(false);
  const [seenPages, setSeenPages] = useState<{ chooseAi: boolean; mail: boolean }>({
    chooseAi: false,
    mail: false,
  });
  const onWeb = onTheWeb();
  const selfHosted = useQuery(selfHostedQuery());
  const isSelfHosted = selfHosted.data === true;
  const model = useQuery({
    ...modelKeyQuery(engine),
    enabled: isSelfHosted || onWeb,
  });
  const hasAi = !!model.data && model.data.use !== "needs-key";
  const asksMail = hasAi && !pastMail;
  const connectors = useQuery({
    ...connectorsQuery(connectorsSource),
    enabled: isSelfHosted || onWeb,
  });
  const step = onboardingStep({
    selfHosted: selfHosted.isPending ? undefined : isSelfHosted,
    onWeb,
    model: model.isPending ? undefined : (model.data ?? null),
    // A query never started stays pending, so one onboarding doesn't need reads as failed.
    connectors: !asksMail
      ? null
      : connectors.isPending
        ? undefined
        : (connectors.data?.connectors ?? null),
    pastMail,
  });

  if (step.kind === "choose-ai" && !seenPages.chooseAi) {
    setSeenPages((prev) => ({ ...prev, chooseAi: true }));
  } else if (step.kind === "connect-mail" && !seenPages.mail) {
    setSeenPages((prev) => ({ ...prev, mail: true }));
  }

  const progress =
    step.kind === "reading"
      ? undefined
      : onboardingPageProgress({
          current: step.kind,
          sawChooseAi: seenPages.chooseAi,
          sawMail: seenPages.mail,
          hasMail: hasMailOffers(connectors.data?.connectors, { hosted: !isSelfHosted }),
          hasPermissions: !onLinux() && !onWeb,
        });

  switch (step.kind) {
    case "reading":
      return <TakeoverFrame center>{null}</TakeoverFrame>;
    case "choose-ai":
      return (
        <ChooseAi
          model={step.model}
          foot={
            progress && progress.total > 1 ? <OnboardingProgress progress={progress} /> : undefined
          }
        />
      );
    case "connect-mail":
      return (
        <ConnectMailAndCalendar
          offers={step.offers}
          progress={progress}
          onNext={() => setPastMail(true)}
        />
      );
    case "permissions":
      if (onLinux() || onWeb)
        return <NothingToAsk onFinish={props.onFinish} unfinished={props.unfinished} />;
      return <LetAtlasIn {...props} progress={progress} />;
    default: {
      const _exhaustive: never = step;
      return _exhaustive;
    }
  }
}

function NothingToAsk({ onFinish, unfinished }: { onFinish: () => void; unfinished: boolean }) {
  const finished = useRef(false);
  useEffect(() => {
    if (finished.current) return;
    finished.current = true;
    onFinish();
  }, [onFinish]);
  if (!unfinished) return null;
  return (
    <TakeoverFrame center foot={<TakeoverFoot next={onFinish} nextLabel="Open Atlas" />}>
      <p role="alert" className="m-0 text-meta text-ink-2">
        {SERVER_ANSWERED_BADLY}
      </p>
    </TakeoverFrame>
  );
}

function LetAtlasIn({
  onFinish,
  finishing,
  unfinished,
  progress,
}: {
  onFinish: (grantsReady?: boolean) => void;
  finishing: boolean;
  unfinished: boolean;
  progress?: PageProgress | undefined;
}) {
  const windows = asksOnlyTheMic();
  const control = useComputerControl();
  const checklist = useGrantChecklist();
  const rows = onboardingRows(windows);
  const needed = rows.filter((row) => !row.optional);
  const later = rows.filter((row) => row.optional);
  const ready = readyToGoOn(rows, checklist.states);
  const pendingNeeded = needed
    .map((row) => row.key)
    .filter((key) => checklist.states?.[key] !== "granted");
  const showSetupAll = !windows && checklist.states !== null && pendingNeeded.length > 1;
  return (
    <TakeoverFrame
      foot={
        <TakeoverFoot
          left={<WhereTheyAre progress={progress} />}
          next={() => void control.save(() => onFinish(ready))}
          canGoOn={!finishing && !control.saving}
          nextLabel={
            finishing
              ? "Opening Atlas"
              : control.saving
                ? "Saving"
                : control.change
                  ? "Save and open Atlas"
                  : ready
                    ? "Open Atlas"
                    : "Skip for now"
          }
        />
      }
    >
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <h1 tabIndex={-1} className="m-0 font-display text-page font-normal">
            {windows ? "Let Atlas in." : "Let Atlas in on this Mac."}
          </h1>
          <p className="m-0 text-body text-ink-2">
            {windows
              ? "One permission, so Atlas can hear you. You can change it later."
              : "Allow what you want now so Atlas works in every app. You can skip and change any of these later."}
          </p>
        </div>
        {showSetupAll && (
          <Button
            size="sm"
            variant="primary"
            disabled={checklist.asking !== null}
            onClick={() => void checklist.guideAll(pendingNeeded)}
          >
            Set up all permissions
          </Button>
        )}
      </div>
      {!windows && (
        <ComputerControl
          control={control}
          ready={
            checklist.states?.accessibility === "granted" &&
            checklist.states.screen_recording === "granted"
          }
        />
      )}
      <GrantRows rows={needed} checklist={checklist} />
      {later.length > 0 && (
        <section aria-label={LATER} className="flex flex-col gap-2">
          <div className="flex items-center justify-between px-1">
            <span className="text-meta font-medium text-ink-2">{LATER}</span>
            <span className="text-faint text-ink-3">Optional</span>
          </div>
          <GrantRows rows={later} checklist={checklist} label={LATER} />
        </section>
      )}
      {unfinished && (
        <p role="alert" className="m-0 text-meta text-ink-2">
          {SERVER_ANSWERED_BADLY}
        </p>
      )}
    </TakeoverFrame>
  );
}

const LATER = "Add now or later";

function WhereTheyAre({ progress }: { progress?: PageProgress | undefined }) {
  const settingUp = useStore(useReach().$reach) === "setting-up";
  return (
    <span className="flex flex-wrap items-center gap-x-4 gap-y-1 text-meta text-ink-3">
      <OnboardingProgress progress={progress} />
      {settingUp && (
        <span role="status" className="flex items-center gap-2 text-ink-2">
          <Orb size={18} state="working" />
          Setting up your Atlas, about a minute
        </span>
      )}
    </span>
  );
}
