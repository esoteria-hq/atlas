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
import { Icon } from "../../components/icon";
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
import { GrantRows, useGrantChecklist } from "./GrantChecklist";
import { type GrantRow, neededProgress, onboardingRows, readyToGoOn } from "./grant-rows";
import { onboardingStep } from "./steps";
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

  if (onTheWeb()) return <NothingToAsk onFinish={finish} unfinished={unfinished} />;
  return <OnThisComputer onFinish={finish} finishing={finishing} unfinished={unfinished} />;
}

function OnThisComputer(props: Parameters<typeof LetAtlasIn>[0]) {
  const engine = useEngine();
  const connectorsSource = useConnectorsApi();
  const [pastMail, setPastMail] = useState(false);
  const selfHosted = useQuery(selfHostedQuery());
  const model = useQuery({ ...modelKeyQuery(engine), enabled: selfHosted.data === true });
  const hasAi = !!model.data && model.data.use !== "needs-key";
  const asksMail = hasAi && !pastMail;
  const connectors = useQuery({ ...connectorsQuery(connectorsSource), enabled: asksMail });
  const step = onboardingStep({
    selfHosted: selfHosted.isPending ? undefined : selfHosted.data === true,
    model: model.isPending ? undefined : (model.data ?? null),
    // A query never started stays pending, so one onboarding doesn't need reads as failed.
    connectors: !asksMail
      ? null
      : connectors.isPending
        ? undefined
        : (connectors.data?.connectors ?? null),
    pastMail,
  });
  switch (step.kind) {
    case "reading":
      return <TakeoverFrame center>{null}</TakeoverFrame>;
    case "choose-ai":
      return <ChooseAi model={step.model} />;
    case "connect-mail":
      return <ConnectMailAndCalendar offers={step.offers} onNext={() => setPastMail(true)} />;
    case "permissions":
      if (onLinux())
        return <NothingToAsk onFinish={props.onFinish} unfinished={props.unfinished} />;
      return <LetAtlasIn {...props} />;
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
}: {
  onFinish: (grantsReady?: boolean) => void;
  finishing: boolean;
  unfinished: boolean;
}) {
  const windows = asksOnlyTheMic();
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
          left={<WhereTheyAre rows={rows} checklist={checklist} />}
          next={() => onFinish(ready)}
          canGoOn={!finishing}
          nextLabel={finishing ? "Opening Atlas" : ready ? "Open Atlas" : "Skip for now"}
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
      <GrantRows rows={needed} checklist={checklist} />
      {later.length > 0 && (
        <details className="group flex flex-col gap-2">
          <summary className="flex cursor-pointer list-none items-center justify-between px-1 py-0.5 text-meta text-ink-3 select-none hover:text-ink [&::-webkit-details-marker]:hidden">
            <span>
              {LATER} ({later.length})
            </span>
            <Icon name="down" size="xs" className="transition-transform group-open:rotate-180" />
          </summary>
          <div className="mt-2">
            <GrantRows rows={later} checklist={checklist} label={LATER} />
          </div>
        </details>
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

function WhereTheyAre({
  rows,
  checklist,
}: {
  rows: readonly GrantRow[];
  checklist: ReturnType<typeof useGrantChecklist>;
}) {
  const settingUp = useStore(useReach().$reach) === "setting-up";
  const { allowed, of } = neededProgress(rows, checklist.states);
  return (
    <span className="flex flex-wrap items-center gap-x-4 gap-y-1 text-meta text-ink-3">
      {checklist.states && (
        <output className="flex items-center gap-2">
          <span aria-hidden="true" className="flex gap-1">
            {Array.from({ length: of }, (_, at) => (
              <span
                key={at}
                className={`h-1 w-5 rounded-full ${at < allowed ? "bg-done" : "bg-hair"}`}
              />
            ))}
          </span>
          {allowed} of {of} allowed
        </output>
      )}
      {settingUp && (
        <span role="status" className="flex items-center gap-2 text-ink-2">
          <Orb size={18} state="working" />
          Setting up your Atlas, about a minute
        </span>
      )}
    </span>
  );
}
