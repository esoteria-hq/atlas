// Settings' Account (old Atlas apps/desktop/src/renderer/views/atlas/SettingsAccount.tsx):
// who is signed in, as a header with their initials, name and email over the rows Name, edited in
// place up to 60 characters, and Email, each value beside its label; on the website, the browser's
// notifications, allowed from the user's click; their Atlas mailboxes and when each ends
// (AtlasMailboxes.tsx); the browsers, computers and phones signed in to their Atlas, this one
// marked, each other one with its own Sign out behind its confirm; on the website, Get the Mac app
// once one is published; then Sign out of Atlas, behind its confirm: the browser returns to
// sign-in; on the desktop its sign-in ends, the engine forgets it, main drops its key and opens
// again on Signed out; and Delete my account, on the Plan's page at the user's server, where the
// typed-email confirm is. Billing (BillingTab.tsx) holds the Plan and the Atlas balance.
// A rename reaches the rail's account row and Home's greeting only once it saved. An Atlas that
// keeps no settings shows the name but offers no rename and no Sign out.
import { useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, useState } from "react";
import type { BrowserAlertsBridge } from "../../../preload/bridge";
import { useMailAccount } from "../../api/mail";
import { useAccountView, usePlan } from "../../api/plan";
import { REP_KEY, useRep } from "../../api/rep";
import { useSelfHosted } from "../../api/self-hosted";
import { DEVICES_KEY, type Device, useDevices, useSettings } from "../../api/settings";
import { useSources } from "../../api/sources";
import { Icon, type IconName } from "../../components/icon";
import { GetTheMacApp, MAC_APP_GIVES, macAppToOffer } from "../../components/needs-the-app";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { onTheWeb } from "../../lib/platform";
import { whenOf } from "../../lib/time";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { SourceMonitoring } from "../connectors";
import { initials } from "../rolodex";
import { AtlasMailboxesSection } from "./AtlasMailboxes";
import { SettingsFrame } from "./SettingsPage";
import {
  BOX,
  Confirm,
  Group,
  NOT_ANSWERED,
  notSaved,
  NOTE,
  OffNote,
  Row,
  ROWS,
  VALUE,
  ValueRow,
} from "./settings-parts";

/** The longest name Atlas keeps. */
const MAX_NAME = 60;

export function AccountTab() {
  const name = useRep().data?.name?.trim() ?? "";
  // The mailbox Atlas reads, else the email the account was made with.
  const mailbox = useMailAccount().data?.account;
  const signedUpAs = useAccountView().data?.email;
  const email = mailbox ?? signedUpAs ?? null;
  const changes = useSettings().data != null;
  const selfHosted = useSelfHosted();
  // A self-hosted Atlas has no sign-in to come back through, so it offers no Sign out.
  const signsOut = changes && !selfHosted;
  const offline = useOffline();
  const browserAlerts = window.atlas.browserAlerts;
  return (
    <SettingsFrame tab="account">
      <section aria-label="You" className={cn(BOX, "overflow-hidden")}>
        <div className="flex items-center gap-4 px-5 py-[18px]">
          <span
            aria-hidden="true"
            className="grid size-12 flex-none place-items-center rounded-full bg-paper-3 text-body font-bold text-ink-2"
          >
            {name ? initials(name) : ""}
          </span>
          <span className="flex min-w-0 flex-col gap-0.5 [&>*]:truncate">
            <b className="text-row font-bold text-ink">{name || "You"}</b>
            {email && <span className="text-meta text-ink-3">{email}</span>}
          </span>
        </div>
        <ul className="m-0 flex list-none flex-col p-0 [&>li+li]:border-t [&>li+li]:border-hair-2">
          <NameField key={name} name={name} fixed={!changes} />
          {email && (
            <ValueRow label="Email">
              <span className="min-w-0 truncate text-body text-ink">{email}</span>
            </ValueRow>
          )}
        </ul>
      </section>
      {browserAlerts && <BrowserAlerts alerts={browserAlerts} />}
      <AtlasMailboxesSection />
      <Devices />
      {onTheWeb() && <MacAppLine />}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {signsOut && <SignOut />}
        <DeleteAccountLink />
      </div>
      {changes && offline && (
        <OffNote waits={signsOut ? "Renaming and signing out wait" : "Renaming waits"} />
      )}
    </SettingsFrame>
  );
}

/** The name, plain text that becomes editable where it stands: Enter or leaving it saves, Escape
 * keeps the old one. `fixed`: this Atlas keeps no settings, so there is no rename. */
function NameField({ name, fixed }: { name: string; fixed: boolean }) {
  const sources = useSources();
  const queries = useQueryClient();
  const offline = useOffline();
  const [value, setValue] = useState(name);
  const long = [...value].length >= MAX_NAME;
  const readOnly = offline || fixed;
  const save = async () => {
    const next = value.replace(/\s+/g, " ").trim();
    if (!next || next === name) {
      setValue(name);
      return;
    }
    try {
      await sources.renameRep(next);
      await queries.invalidateQueries({ queryKey: REP_KEY });
      toast(`Saved. You're ${next} across Atlas.`);
    } catch (error) {
      setValue(name);
      toast(notSaved(error));
    }
  };
  const onKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      event.currentTarget.blur();
    } else if (event.key === "Escape") {
      // Kept here, so the window's Escape-back doesn't hear it.
      event.preventDefault();
      setValue(name);
      const input = event.currentTarget;
      nextFrame(() => input.blur());
    }
  };
  return (
    <ValueRow label="Name" anchor="name">
      <input
        aria-label="Name"
        aria-describedby={long ? "name-note" : undefined}
        readOnly={readOnly}
        title={readOnly && !fixed ? `${NOT_ANSWERED} Rename when it's back.` : undefined}
        spellCheck={false}
        maxLength={MAX_NAME}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={onKey}
        onBlur={() => void save()}
        // Plain text until pointed at or focused, its words in the Email value's column.
        className="peer -ml-2.5 h-9 min-w-0 flex-1 rounded-inset bg-transparent px-2.5 text-body text-ink outline-none [&:not(:read-only)]:hover:bg-paper-3 focus-visible:bg-paper focus-visible:shadow-[inset_0_0_0_1px_var(--color-hair)]"
      />
      {long ? (
        <span id="name-note" className="flex-none text-faint text-ink-3">
          {`Names can be up to ${MAX_NAME} characters.`}
        </span>
      ) : (
        !readOnly && (
          <span aria-hidden="true" className="flex-none text-faint text-ink-3 peer-focus:hidden">
            Click to change
          </span>
        )
      )}
    </ValueRow>
  );
}

/** At the website: the browser's notifications, while Atlas's tab is open, allowed from a click;
 * without them the tab says it. */
function BrowserAlerts({ alerts }: { alerts: BrowserAlertsBridge }) {
  const [state, setState] = useState(alerts.state);
  return (
    <Group title="Notifications" anchor="notifications">
      <ul className={ROWS}>
        <Row
          title="When Atlas needs you"
          sub="A notification from this browser while Atlas's tab is open."
        >
          {state === "prompt" ? (
            <Button size="sm" onClick={() => void alerts.ask().then(setState)}>
              Allow notifications
            </Button>
          ) : (
            <span className={VALUE}>
              {state === "granted"
                ? "On in this browser"
                : state === "denied"
                  ? "Blocked: allow notifications for this site in your browser's settings"
                  : "This browser shows none: Atlas says it in the tab"}
            </span>
          )}
        </Row>
      </ul>
    </Group>
  );
}

/** When a device was last seen, in words: "In use now" only of one seen in the last twelve
 * minutes. */
export function seenWords(d: Device, now: Date): string {
  // The device showing this is in use, however long ago the engine last noted it (live
  // 2026-10-20 "Last seen today 2:12 pm · this device" at 2:33).
  if (d.here) return "In use now";
  const seen = Date.parse(d.lastSeen);
  if (Number.isNaN(seen)) return "Last seen at an unknown time";
  if ((now.getTime() - seen) / 60_000 < 12) return "In use now";
  return `Last seen ${whenOf(seen, now)}`;
}

/** The model line under a device's name, without the name it repeats: "Apple M4". */
export function modelLine(d: Pick<Device, "name" | "model">): string | null {
  const model = d.model?.trim();
  if (!model) return null;
  const name = d.name.trim();
  if (model.toLowerCase() === name.toLowerCase()) return null;
  const rest = model.toLowerCase().startsWith(name.toLowerCase())
    ? model.slice(name.length).replace(/^[\s·,:-]+/, "")
    : model;
  return rest || null;
}

/** Each kind of device's mark. */
const DEVICE_ICONS: Readonly<Record<NonNullable<Device["kind"]>, IconName>> = {
  phone: "phone",
  tablet: "phone",
  laptop: "computer",
  desktop: "computer",
  browser: "browser",
};

function Devices() {
  const read = useDevices();
  const devices = read.data;
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date();
  return (
    <Group title="Devices" sub="Where you're signed in to Atlas" anchor="signed-in-on">
      {read.isPending ? (
        <Skeleton />
      ) : !devices ? (
        <p className={NOTE}>
          Atlas can't read your devices right now, so it shows none rather than guess.
        </p>
      ) : devices.length === 0 ? (
        <p className={NOTE}>
          No device has checked in yet. Each one shows here the first time it does.
        </p>
      ) : (
        <div className={BOX}>
          {devices.map((d) => (
            <article
              key={d.id}
              aria-label={d.name}
              className="flex min-h-[60px] flex-wrap items-center gap-x-3.5 gap-y-2 px-5 py-3"
            >
              <Icon name={DEVICE_ICONS[d.kind ?? "desktop"]} size="m" className="text-ink-2" />
              <span className="flex min-w-[160px] flex-1 flex-col gap-0.5">
                <b className="text-body font-medium text-ink">{d.name}</b>
                <span className="text-faint text-ink-3">
                  {/* The one the user is on says so, and nothing else (R53). */}
                  {d.here ? (
                    <span>This device</span>
                  ) : (
                    <>
                      {modelLine(d) && (
                        <>
                          <span>{modelLine(d)}</span>
                          {" · "}
                        </>
                      )}
                      <span>{seenWords(d, now)}</span>
                    </>
                  )}
                </span>
                <SourceMonitoring connectionId={d.id} />
              </span>
              {d.signedInAs && !d.here && <SignOutDevice device={d} />}
            </article>
          ))}
        </div>
      )}
    </Group>
  );
}

/** One other device's Sign out, behind its confirm. */
function SignOutDevice({ device }: { device: Device }) {
  const sources = useSources();
  const queries = useQueryClient();
  const offline = useOffline();
  const [asking, setAsking] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const signOut = async () => {
    setLeaving(true);
    const done = await attempt(
      sources.signOutDevice(device).then(async () => {
        setAsking(false);
        toast(`${device.name} is signed out.`);
        await queries.invalidateQueries({ queryKey: DEVICES_KEY });
      }),
    );
    if (!done.ok) {
      toast(`Atlas couldn't sign ${device.name} out. Nothing changed.`);
      setAsking(false);
    }
    setLeaving(false);
  };
  return (
    <>
      <Button
        size="sm"
        aria-label={`Sign out ${device.name}`}
        disabled={offline}
        onClick={() => setAsking(true)}
      >
        Sign out
      </Button>
      {asking && (
        <Confirm
          title={`Sign out ${device.name}?`}
          keep="Keep it signed in"
          go="Sign out"
          going="Signing out"
          busy={leaving}
          offline={offline}
          onKeep={() => setAsking(false)}
          onGo={() => void signOut()}
        >
          <p className="m-0 text-body">
            Atlas stops working there until you sign in on it again. Your data stays.
          </p>
        </Confirm>
      )}
    </>
  );
}

/** Sign out of Atlas, behind its confirm; once out, the window is on Signed out. */
function SignOut() {
  const sources = useSources();
  const navigator = useNavigator();
  const offline = useOffline();
  const [asking, setAsking] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const signOut = async () => {
    setLeaving(true);
    try {
      await sources.signOut();
      navigator.go("signedOut");
    } catch {
      toast("Atlas could not sign you out. Nothing changed.");
      setLeaving(false);
    }
  };
  return (
    <>
      <span data-ui-anchor="sign-out" className="flex">
        <SignOutKey disabled={offline} onClick={() => setAsking(true)} />
      </span>
      {asking && (
        <Confirm
          title="Sign out of Atlas?"
          keep="Stay signed in"
          go="Sign out"
          going="Signing out"
          busy={leaving}
          offline={offline}
          onKeep={() => setAsking(false)}
          onGo={() => void signOut()}
        >
          <p className="m-0 text-body">
            {onTheWeb()
              ? "This browser will be signed out. You can sign in again with your work account. Your other devices stay signed in, and your data stays."
              : "Atlas stops working on this computer until Esoteria signs it back in. Your other computers stay signed in, and your data stays."}
          </p>
          {offline && <OffNote waits="Signing out waits" />}
        </Confirm>
      )}
    </>
  );
}

/** Sign out of Atlas's key, Account's alone: words in the warning red, since it ends this
 * computer's sign-in, with no surface, set in 4 px as the groups' headings are so the words start
 * under theirs. */
function SignOutKey({ disabled, onClick }: { disabled: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="inline-flex h-9 items-center px-1 text-body font-medium text-warn hover:underline focus-visible:rounded-inset focus-visible:outline-2 focus-visible:outline-current disabled:opacity-50 disabled:hover:no-underline"
    >
      Sign out of Atlas
    </button>
  );
}

/** On the website: the Mac app and what it adds, once one is published. */
function MacAppLine() {
  if (!macAppToOffer(useAccountView().data)) return null;
  return (
    <p className="m-0 flex flex-wrap items-center gap-x-2 px-1 text-meta text-ink-2">
      <span>{MAC_APP_GIVES}</span>
      <GetTheMacApp />
    </p>
  );
}

/** Delete my account, a small link at the row's right end, opening where its typed-email confirm
 * is: the Plan's page at the user's server. */
function DeleteAccountLink() {
  if (!usePlan().data) return null;
  return (
    <span data-ui-anchor="delete-account" className="ml-auto text-faint text-ink-3">
      <Button variant="link" onClick={() => void window.atlas.account.openPlan("delete")}>
        Delete my account
      </Button>
    </span>
  );
}
