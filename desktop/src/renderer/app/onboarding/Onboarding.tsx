// Onboarding (old Atlas apps/desktop/src/renderer/views/atlas/GrantChecklist.tsx;
// docs/adr/2026-11-05-onboarding-connects-nothing.md,
// docs/adr/2026-11-13-onboarding-asks-for-folders-and-requires-four.md): Let Atlas in with this
// computer's own permissions, a takeover, and nothing at the website or on Linux, which has no
// helper to allow (it goes straight on to Home, finished as Open Atlas finishes). The four that talking to
// Atlas needs hold Open Atlas; calls and files sit under them, to allow now or later. It also
// shows while a just-paid Atlas is still being set up, since the permissions are this computer's
// alone: the foot says so, and Open Atlas then waits on the Plan's screen. Finishing is remembered
// on this computer (main starts Dictate then) and lands on Home with a word on how to start. On a
// Self-hosted Atlas, Which AI should Atlas use? comes first while the engine has no AI (`needs-key`,
// as at a first launch that set Atlas up here), then Connect your mail and calendar where the
// engine signs in to Google or Microsoft at one press (`steps.ts`).
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useEngine } from "../../api/engine-context";
import { connectorsQuery } from "../../api/connectors";
import { modelKeyQuery } from "../../api/model-key";
import { selfHostedQuery } from "../../api/self-hosted";
import { useSources } from "../../api/sources";
import { ChooseAi } from "../first-launch";
import { Orb } from "../../components/orb/Orb";
import { TakeoverFoot, TakeoverFrame } from "../../components/takeover";
import { toast } from "../../components/toast";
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

/** Lets the welcome toast land after Home has drawn. */
const WELCOME_TOAST_MS = 400;

const SERVER_ANSWERED_BADLY = "Atlas's server answered badly. Give it a moment and try again.";

/** "Hold ⌥Space": Talk to Atlas's key, which works before the helper that hears fn does. */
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

  const finish = () => {
    if (finishing) return;
    setFinishing(true);
    setUnfinished(false);
    void window.atlas.onboarding.finish().then(
      () => {
        // Atlas still being set up (or a Plan that stops it): its screen holds the window until
        // the server says Atlas works, then Home.
        if (isPlanVerdict(reach.$reach.get())) return navigator.go("plan");
        navigator.go("home");
        // Linux has no helper, so no key of Atlas's works in another app there.
        const hold =
          onTheWeb() || onLinux()
            ? "Welcome in. Ask Atlas anything here."
            : `Welcome in. ${talkKey()} in any app and ask about what's on your screen.`;
        after(WELCOME_TOAST_MS, () => toast(hold));
      },
      () => {
        setFinishing(false);
        setUnfinished(true);
      },
    );
  };

  // The website asks for no permission here: the browser asks for the microphone at its first use.
  if (onTheWeb()) return <NothingToAsk onFinish={finish} unfinished={unfinished} />;
  return <OnThisComputer onFinish={finish} finishing={finishing} unfinished={unfinished} />;
}

/** Onboarding on this computer, the screen `onboardingStep` says is due: on a Self-hosted Atlas,
 * Which AI while its engine has none, then Connect your mail and calendar; then Let Atlas in, or on
 * Linux, which has no permission to ask for, straight on to Home. Blank while an answer it waits on
 * is coming, so no screen flashes first. */
function OnThisComputer(props: Parameters<typeof LetAtlasIn>[0]) {
  const engine = useEngine();
  const sources = useSources();
  const [pastMail, setPastMail] = useState(false);
  const selfHosted = useQuery(selfHostedQuery());
  const model = useQuery({ ...modelKeyQuery(engine), enabled: selfHosted.data === true });
  const hasAi = !!model.data && model.data.use !== "needs-key";
  const asksMail = hasAi && !pastMail;
  const connectors = useQuery({ ...connectorsQuery(sources), enabled: asksMail });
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

/** The website and Linux: nothing to ask, so straight on to Home; if that fails, why, and Open
 * Atlas to try again. */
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

/** Let Atlas in: the permissions talking to Atlas needs, each asked by the user's own press, which
 * Open Atlas waits for; under them, on a Mac, calls and files to allow now or later. Never at the
 * website, which asks for none. On a Mac, Glances is on already (Settings › Privacy turns it
 * off), so it asks nothing here. */
function LetAtlasIn({
  onFinish,
  finishing,
  unfinished,
}: {
  onFinish: () => void;
  finishing: boolean;
  /** Finishing failed, so the user is told and may try again. */
  unfinished: boolean;
}) {
  const windows = asksOnlyTheMic();
  const checklist = useGrantChecklist();
  const rows = onboardingRows(windows);
  const needed = rows.filter((row) => !row.optional);
  const later = rows.filter((row) => row.optional);
  const ready = readyToGoOn(rows, checklist.states);
  return (
    <TakeoverFrame
      foot={
        <TakeoverFoot
          left={<WhereTheyAre rows={rows} checklist={checklist} />}
          next={onFinish}
          canGoOn={ready && !finishing}
          nextLabel={finishing ? "Opening Atlas" : "Open Atlas"}
        />
      }
    >
      <div className="flex flex-col gap-2">
        <h1 tabIndex={-1} className="m-0 font-display text-page font-normal">
          {windows ? "Let Atlas in." : "Let Atlas in on this Mac."}
        </h1>
        <p className="m-0 text-body text-ink-2">
          {windows
            ? "One permission, so Atlas can hear you. You can change it later."
            : `${COUNT[needed.length] ?? needed.length} permissions and Atlas works in every app. You can change any of them later.`}
        </p>
      </div>
      <GrantRows rows={needed} checklist={checklist} />
      {later.length > 0 && (
        <div className="flex flex-col gap-2">
          <h2 className="m-0 px-1 text-meta font-normal text-ink-3">{LATER}</h2>
          <GrantRows rows={later} checklist={checklist} label={LATER} />
        </div>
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

/** The foot's left: how many of the needed permissions are allowed, and, while a just-paid Atlas
 * is still being built, that it is. */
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

const COUNT = ["No", "One", "Two", "Three", "Four", "Five"];
