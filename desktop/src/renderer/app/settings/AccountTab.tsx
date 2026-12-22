// Settings' Account: who is signed in, their devices, Sign out, and Delete my account.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/SettingsAccount.tsx.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, useId, useState } from "react";
import type { BrowserAlertsBridge } from "../../../preload/bridge";
import { type LocalProfileSummary, MAX_PROFILE_NAME } from "../../../shared/local-profiles";
import { useAccountApi } from "../../api/engine-account";
import { LOCAL_PROFILES_KEY, useLocalProfiles } from "../../api/local-profiles";
import { type ConnectedMailAccount, type MailProvider, useMailAccount } from "../../api/mail";
import { connectorId } from "../../api/connectors";
import { useConnectorsApi } from "../../api/engine-connectors";
import { useAccountView, usePlan } from "../../api/plan";
import { REP_KEY, useRep } from "../../api/rep";
import {
  atlasPlaceQuery,
  useEngineComputer,
  useEngineHere,
  useSelfHosted,
  useSignsInHere,
} from "../../api/self-hosted";
import { DEVICES_KEY, type Device, useDevices, useSettings } from "../../api/settings";
import { Icon, type IconName } from "../../components/icon";
import { GetTheMacApp, MAC_APP_GIVES, macAppToOffer } from "../../components/needs-the-app";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { deviceWord, onTheWeb } from "../../lib/platform";
import { whenOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { forgetTyped } from "../../store/sign-out";
import { type ThemeChoice, useTheme } from "../../store/theme";
import { SourceMonitoring } from "../connectors";
import { accountInitials } from "../rolodex";
import { SettingsFrame } from "./SettingsFrame";
import {
  BOX,
  Confirm,
  FIELD,
  Group,
  NOT_ANSWERED,
  notSaved,
  NOTE,
  OffNote,
  Row,
  ROWS,
  Segmented,
  StatusDot,
  VALUE,
} from "./settings-parts";

const MAX_NAME = 60;

const MAIL_PROVIDER_NAME: Readonly<Record<MailProvider, string>> = {
  google: "Google",
  microsoft: "Microsoft",
};

const THEME_OPTIONS: readonly { value: ThemeChoice; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
  { value: "obsidian", label: "Obsidian" },
];

function Appearance() {
  const { choice, setTheme } = useTheme();
  return (
    <Group title="Appearance">
      <ul className={ROWS}>
        <Row anchor="appearance" title="Theme">
          <Segmented
            label="Theme"
            value={choice}
            options={THEME_OPTIONS}
            size="sm"
            onChange={setTheme}
          />
        </Row>
      </ul>
    </Group>
  );
}

export function AccountTab() {
  const name = useRep().data?.name?.trim() ?? "";
  const mailAccount = useMailAccount().data ?? null;
  const mailbox = mailAccount?.account;
  const signedUpAs = useAccountView().data?.email;
  const email = mailbox ?? signedUpAs ?? null;
  const changes = useSettings().data != null;
  const offline = useOffline();
  const selfHosted = useSelfHosted();
  const here = useEngineHere();
  const place = useQuery({ ...atlasPlaceQuery(), enabled: selfHosted && here === false }).data;
  const elsewhere = place?.on === "another-computer" ? place : null;
  const localDesktop = selfHosted && !onTheWeb();
  const localProfiles = useLocalProfiles(localDesktop && here === true).data ?? null;
  const activeProfile = localProfiles?.supported
    ? (localProfiles.profiles.find((p) => p.active) ?? null)
    : null;
  const showProfileLabel =
    activeProfile !== null &&
    ((localProfiles?.profiles.length ?? 0) > 1 || activeProfile.name !== "Default");
  const localSubtitle = localDesktop
    ? here === false
      ? `Atlas on ${elsewhere?.computer ?? "another computer"}`
      : showProfileLabel
        ? `${activeProfile.name} profile · Local Atlas on this ${deviceWord()}`
        : `Local Atlas on this ${deviceWord()}`
    : null;
  const navigator = useNavigator();
  const browserAlerts = window.atlas.browserAlerts;
  return (
    <SettingsFrame tab="account">
      <section aria-label="You" className={cn(BOX, "overflow-hidden")}>
        <ProfileHeader
          key={name}
          name={name}
          email={localDesktop ? null : email}
          subtitle={localSubtitle}
          initialsEmail={email}
          fixed={!changes}
        />
        {localDesktop && mailAccount && <ConnectedMailRow mail={mailAccount} />}
      </section>
      {browserAlerts && <BrowserAlerts alerts={browserAlerts} />}
      <Appearance />
      {localDesktop && localProfiles?.supported && (
        <LocalProfilesSection profiles={localProfiles.profiles} />
      )}
      <Devices />
      {onTheWeb() && <MacAppLine />}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {changes && <SignOut mailAccount={mailAccount} />}
        {changes && localDesktop && mailAccount && (
          <span className="text-faint text-ink-3">
            To sign out of {MAIL_PROVIDER_NAME[mailAccount.provider]}, use{" "}
            <Button variant="link" onClick={() => navigator.go("connectors")}>
              Connectors
            </Button>
            .
          </span>
        )}
        <DeleteAccountLink />
      </div>
      {changes && offline && <OffNote waits="Renaming and signing out wait" />}
    </SettingsFrame>
  );
}

function ConnectedMailRow({ mail }: { mail: ConnectedMailAccount }) {
  const navigator = useNavigator();
  const provider = MAIL_PROVIDER_NAME[mail.provider];
  return (
    <div className="flex min-h-[52px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
      <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
        <b className="text-body font-medium text-ink">Connected email</b>
        <span className="truncate text-faint text-ink-3">
          {mail.account} ({provider}) &middot; managed separately from Atlas sign-out
        </span>
      </span>
      <Button size="sm" onClick={() => navigator.go("connectors")}>
        Manage in Connectors
      </Button>
    </div>
  );
}

function profileInitial(name: string): string {
  const first = [...name.trim()][0];
  return first ? first.toUpperCase() : "P";
}

function LocalProfilesSection({ profiles }: { profiles: readonly LocalProfileSummary[] }) {
  const queries = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [draftName, setDraftName] = useState("");
  const [creating, setCreating] = useState(false);
  const [switchingId, setSwitchingId] = useState<string | null>(null);
  const busy = creating || switchingId !== null;
  const bridge = window.atlas.localProfiles;

  const createProfile = async () => {
    if (!bridge) return;
    const trimmed = draftName.trim();
    if (!trimmed) return;
    setCreating(true);
    const created = await attempt(bridge.create(trimmed));
    setCreating(false);
    if (!created.ok) {
      toast("Atlas could not create that profile.");
      return;
    }
    if (!created.value.ok) {
      toast(created.value.reason);
      return;
    }
    setDraftName("");
    setAdding(false);
    await queries.invalidateQueries({ queryKey: LOCAL_PROFILES_KEY });
    toast(`Created ${created.value.profile.name}. Press Switch to open it.`);
  };

  const switchProfile = async (profile: LocalProfileSummary) => {
    if (!bridge) return;
    setSwitchingId(profile.id);
    const switched = await attempt(bridge.switchTo(profile.id));
    if (!switched.ok || !switched.value.ok) {
      setSwitchingId(null);
      toast(
        switched.ok && !switched.value.ok
          ? switched.value.reason
          : `Atlas could not switch to ${profile.name}.`,
      );
      return;
    }
    await attempt(forgetTyped());
    const reopened = await attempt(window.atlas.signIn.reopen());
    if (!reopened.ok) {
      setSwitchingId(null);
      toast(`Switched to ${profile.name}. Restart Atlas to open it.`);
    }
  };

  return (
    <Group
      title={`Profiles on this ${deviceWord()}`}
      anchor="local-profiles"
      action={
        !adding && (
          <Button size="sm" disabled={busy} onClick={() => setAdding(true)}>
            New profile
          </Button>
        )
      }
    >
      <div className={BOX}>
        {profiles.map((profile) => (
          <div
            key={profile.id}
            className="flex min-h-[54px] flex-wrap items-center gap-x-3.5 gap-y-2 px-4 py-3"
          >
            <span
              aria-hidden="true"
              className={cn(
                "grid size-8 flex-none place-items-center rounded-full text-faint font-bold",
                profile.active ? "bg-ink text-paper-2" : "bg-paper-3 text-ink-2",
              )}
            >
              {profileInitial(profile.name)}
            </span>
            <span className="flex min-w-[160px] flex-1 flex-col gap-0.5">
              <b className="text-body font-medium text-ink">{profile.name}</b>
              <span className="text-faint text-ink-3">
                {profile.isDefault
                  ? `Default profile on this ${deviceWord()}`
                  : `Separate local workspace on this ${deviceWord()}`}
              </span>
            </span>
            {profile.active ? (
              <StatusDot tone="ok">Active</StatusDot>
            ) : (
              <Button
                size="sm"
                aria-label={`Switch to ${profile.name}`}
                disabled={busy}
                onClick={() => void switchProfile(profile)}
              >
                {switchingId === profile.id ? "Switching" : "Switch"}
              </Button>
            )}
          </div>
        ))}
        {adding && (
          <div className="flex flex-wrap items-center gap-2 px-4 py-3">
            <input
              aria-label="Profile name"
              placeholder="e.g. Work or Personal"
              maxLength={MAX_PROFILE_NAME}
              value={draftName}
              disabled={creating}
              onChange={(event) => setDraftName(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  void createProfile();
                } else if (event.key === "Escape") {
                  event.preventDefault();
                  setAdding(false);
                  setDraftName("");
                }
              }}
              className={cn(FIELD, "min-w-[180px] flex-1")}
            />
            <Button
              variant="primary"
              size="sm"
              disabled={creating || !draftName.trim()}
              onClick={() => void createProfile()}
            >
              {creating ? "Creating" : "Create"}
            </Button>
            <Button
              size="sm"
              disabled={creating}
              onClick={() => {
                setAdding(false);
                setDraftName("");
              }}
            >
              Cancel
            </Button>
          </div>
        )}
      </div>
    </Group>
  );
}

function ProfileHeader({
  name,
  email,
  subtitle,
  initialsEmail,
  fixed,
}: {
  name: string;
  email: string | null;
  subtitle?: string | null;
  initialsEmail?: string | null;
  fixed: boolean;
}) {
  const account = useAccountApi();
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
      await account.renameRep(next);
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
      event.preventDefault();
      setValue(name);
      const input = event.currentTarget;
      nextFrame(() => input.blur());
    }
  };
  const line = subtitle ?? email;
  return (
    <div data-ui-anchor="name" className="flex flex-wrap items-center gap-3.5 px-4 py-3.5">
      <span
        aria-hidden="true"
        className="grid size-11 flex-none place-items-center rounded-full bg-paper-3 text-body font-bold text-ink-2"
      >
        {accountInitials(name, initialsEmail ?? email)}
      </span>
      <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
        <span className="flex items-center gap-2">
          <input
            aria-label="Name"
            placeholder={readOnly || value ? undefined : "Add your name"}
            aria-describedby={long ? "name-note" : undefined}
            readOnly={readOnly}
            title={readOnly && !fixed ? `${NOT_ANSWERED} Rename when it's back.` : undefined}
            spellCheck={false}
            maxLength={MAX_NAME}
            value={value}
            onChange={(event) => setValue(event.target.value)}
            onKeyDown={onKey}
            onBlur={() => void save()}
            className="peer -ml-2 h-8 min-w-0 flex-1 rounded-paper bg-transparent px-2 text-row font-bold text-ink outline-none placeholder:font-normal placeholder:text-ink-3 [&:not(:read-only)]:hover:bg-paper-3 focus-visible:bg-paper focus-visible:shadow-[inset_0_0_0_1px_var(--color-hair)]"
          />
          {long && (
            <span id="name-note" className="flex-none text-faint text-ink-3">
              {`Names can be up to ${MAX_NAME} characters.`}
            </span>
          )}
        </span>
        {line && <span className="truncate text-meta text-ink-3">{line}</span>}
      </span>
    </div>
  );
}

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

/**
 * When a device was last seen, in words: "In use now" only for this one or one seen in twelve
 * minutes.
 */
export function seenWords(d: Device, now: Date): string {
  if (d.here) return "In use now";
  const seen = Date.parse(d.lastSeen);
  if (Number.isNaN(seen)) return "Last seen at an unknown time";
  if ((now.getTime() - seen) / 60_000 < 12) return "In use now";
  return `Last seen ${whenOf(seen, now)}`;
}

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
  const now = useMinute();
  return (
    <Group title="Devices" anchor="signed-in-on">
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
              className="flex min-h-[54px] flex-wrap items-center gap-x-3.5 gap-y-2 px-4 py-3"
            >
              <Icon name={DEVICE_ICONS[d.kind ?? "desktop"]} size="m" className="text-ink-2" />
              <span className="flex min-w-[160px] flex-1 flex-col gap-0.5">
                <b className="text-body font-medium text-ink">{d.name}</b>
                <span className="text-faint text-ink-3">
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
              {d.here ? (
                <StatusDot tone="ok">Active</StatusDot>
              ) : (
                d.signedInAs && <SignOutDevice device={d} />
              )}
            </article>
          ))}
        </div>
      )}
    </Group>
  );
}

function SignOutDevice({ device }: { device: Device }) {
  const account = useAccountApi();
  const queries = useQueryClient();
  const offline = useOffline();
  const [asking, setAsking] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const signOut = async () => {
    setLeaving(true);
    const done = await attempt(
      account.signOutDevice(device).then(async () => {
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

/** A Sign out from the user's own Atlas, in three lines: every window on its key stops at once;
 * what this computer deletes; the way back: Sign in on this computer for the Atlas its installer
 * set up (`signsInHere`), atlas setup for another one here, else a connect code from the computer
 * it runs on (`elsewhere`, its name). */
function selfHostedSignOutWords({
  elsewhere,
  signsInHere,
}: {
  elsewhere: string | null;
  signsInHere: boolean;
}): readonly [string, string, string] {
  const here = `this ${deviceWord()}`;
  const cut = "Every window signed in with this key stops working at once: this one,";
  return [
    elsewhere === null
      ? `${cut} and any on other computers connected to this Atlas.`
      : `${cut} ${elsewhere}'s own, and any on other computers connected to the Atlas on ${elsewhere}.`,
    `On ${here}, Atlas also deletes what it kept for you here: drafts, Glances not yet sent, saved copies of pages, and its log. A meeting still recording stops and is saved to your Atlas first, with any recording waiting to be sent; one that can't be sent is deleted. Your chats, what Atlas knows and your connections stay in your Atlas.`,
    elsewhere !== null
      ? `To come back, run atlas connect on ${elsewhere} and paste its code here.`
      : signsInHere
        ? `To come back, press Sign in on ${here}.`
        : `To come back, run atlas setup on ${here}.`,
  ];
}

async function disconnectConnectedMail(
  connectorsApi: ReturnType<typeof useConnectorsApi>,
  mailAccount: ConnectedMailAccount,
): Promise<void> {
  const { connectors } = await connectorsApi.connectors();
  const target = mailAccount.account.toLowerCase();
  const matching = connectors.filter(
    (c) =>
      (c.status === "on" || c.status === "need") &&
      connectorId(c) === mailAccount.provider &&
      (!c.identity?.account || c.identity.account.toLowerCase() === target),
  );
  for (const connection of matching) {
    await connectorsApi.disconnect(connection.id, "keep");
  }
}

function SignOut({ mailAccount }: { mailAccount: ConnectedMailAccount | null }) {
  const accountApi = useAccountApi();
  const connectorsApi = useConnectorsApi();
  const navigator = useNavigator();
  const offline = useOffline();
  const account = useAccountView();
  const selfHosted = useSelfHosted();
  const here = useEngineHere();
  const computer = useEngineComputer();
  const place = useQuery({ ...atlasPlaceQuery(), enabled: selfHosted && here === false }).data;
  const elsewhere = place?.on === "another-computer" ? place : null;
  const signsInHere = useSignsInHere(selfHosted && here === true);
  const everyComputer = account.isSuccess && account.data === null;
  const localDesktop = selfHosted && !onTheWeb();
  const [asking, setAsking] = useState(false);
  const [disconnectMail, setDisconnectMail] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const disconnectId = useId();
  const mailProviderName = mailAccount ? MAIL_PROVIDER_NAME[mailAccount.provider] : null;
  const closeAsk = () => {
    setAsking(false);
    setDisconnectMail(false);
  };
  const signOut = async () => {
    setLeaving(true);
    if (localDesktop && mailAccount && disconnectMail) {
      const disconnected = await attempt(disconnectConnectedMail(connectorsApi, mailAccount));
      if (!disconnected.ok) {
        toast(
          `Atlas could not disconnect ${MAIL_PROVIDER_NAME[mailAccount.provider]}. Nothing changed.`,
        );
        setLeaving(false);
        return;
      }
    }
    const left = await attempt(accountApi.signOut());
    if (!left.ok) {
      toast("Atlas could not sign you out. Nothing changed.");
      setLeaving(false);
      return;
    }
    navigator.go("signedOut");
  };
  return (
    <>
      <span data-ui-anchor="sign-out" className="flex">
        <SignOutKey
          disabled={offline}
          onClick={() => {
            setDisconnectMail(false);
            setAsking(true);
          }}
        />
      </span>
      {asking && (
        <Confirm
          title="Sign out of Atlas?"
          keep="Stay signed in"
          go="Sign out"
          going="Signing out"
          busy={leaving}
          offline={offline}
          onKeep={closeAsk}
          onGo={() => void signOut()}
        >
          {localDesktop ? (
            <>
              {selfHostedSignOutWords({
                elsewhere: here === false ? (elsewhere?.computer ?? "the other computer") : null,
                signsInHere: signsInHere === true,
              }).map((line) => (
                <p key={line} className="m-0 text-body">
                  {line}
                </p>
              ))}
              {mailAccount && mailProviderName && (
                <div className="flex items-start gap-2.5 rounded-paper bg-paper-3 px-3.5 py-2.5 text-body text-ink">
                  <input
                    id={disconnectId}
                    type="checkbox"
                    checked={disconnectMail}
                    disabled={leaving || offline}
                    onChange={(event) => setDisconnectMail(event.target.checked)}
                    className="mt-1 size-4 flex-none accent-ink"
                  />
                  <div className="flex flex-col gap-0.5">
                    <label htmlFor={disconnectId} className="cursor-pointer font-medium text-ink">
                      Also disconnect {mailProviderName} ({mailAccount.account})
                    </label>
                    <span className="text-faint text-ink-3">
                      Leave unchecked to keep {mailProviderName} connected when you come back. Check
                      to revoke {mailProviderName} access now.
                    </span>
                  </div>
                </div>
              )}
            </>
          ) : (
            <p className="m-0 text-body">
              {onTheWeb()
                ? selfHosted
                  ? "This browser will be signed out. You can sign in again with a connect code or your profile token. Your other devices stay signed in, and your data stays."
                  : "This browser will be signed out. You can sign in again with your work account. Your other devices stay signed in, and your data stays."
                : everyComputer
                  ? `This signs out every computer that uses this Atlas, this one too. To sign back in, run atlas setup on ${computer}. Your chats, what Atlas knows and your connections stay.`
                  : "Atlas stops working on this computer until esoteria signs it back in. Your other computers stay signed in, and your data stays."}
            </p>
          )}
          {offline && <OffNote waits="Signing out waits" />}
        </Confirm>
      )}
    </>
  );
}

function SignOutKey({ disabled, onClick }: { disabled: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="inline-flex h-9 items-center px-1 text-body font-medium text-ink-2 hover:text-ink hover:underline focus-visible:rounded-inset focus-visible:outline-2 focus-visible:outline-current disabled:opacity-50 disabled:hover:no-underline"
    >
      Sign out of Atlas
    </button>
  );
}

function MacAppLine() {
  if (!macAppToOffer(useAccountView().data)) return null;
  return (
    <p className="m-0 flex flex-wrap items-center gap-x-2 px-1 text-meta text-ink-2">
      <span>{MAC_APP_GIVES}</span>
      <GetTheMacApp />
    </p>
  );
}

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
