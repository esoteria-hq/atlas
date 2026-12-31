// Settings' Account: who is signed in, their devices, Sign out, and Delete my account.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/SettingsAccount.tsx.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, type ReactNode, useState } from "react";
import type { BrowserAlertsBridge } from "../../../preload/bridge";
import { type LocalProfileSummary, MAX_PROFILE_NAME } from "../../../shared/local-profiles";
import { useAccountApi } from "../../api/engine-account";
import { LOCAL_PROFILES_KEY, useLocalProfiles } from "../../api/local-profiles";
import { type ConnectedMailAccount, useMailAccount } from "../../api/mail";
import { useAccountView, usePlan } from "../../api/plan";
import { REP_KEY, useRep } from "../../api/rep";
import { atlasPlaceQuery, useEngineHere, useSelfHosted } from "../../api/self-hosted";
import { DEVICES_KEY, type Device, useDevices, useSettings } from "../../api/settings";
import { Face } from "../../components/face";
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
import { useLastKnown } from "../../store/me";
import { useOffline } from "../../store/reach";
import { forgetTyped } from "../../store/sign-out";
import { SourceMonitoring } from "../connectors";
import { accountInitials } from "../rolodex";
import { SettingsFrame } from "./SettingsFrame";
import { ThemePicker } from "./ThemePicker";
import {
  BOX,
  Confirm,
  FIELD,
  Group,
  LIT,
  NOT_ANSWERED,
  notSaved,
  NOTE,
  OffNote,
  Row,
  ROWS,
  TWO,
  StatusDot,
  VALUE,
} from "./settings-parts";
import { MAIL_PROVIDER_NAME, SignOut } from "./SignOut";

const MAX_NAME = 60;

export function AccountTab() {
  const user = useRep().data;
  const known = useLastKnown(null);
  const name = (user ? user.name?.trim() : known?.name) ?? "";
  const mailAccount = useMailAccount().data ?? null;
  const mailbox = mailAccount?.account;
  const signedUpAs = useAccountView().data?.email;
  const email = mailbox ?? signedUpAs ?? (user ? null : (known?.email ?? null));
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
      <section aria-label="You" className={cn(LIT, "[&>*+*]:border-t [&>*+*]:border-hair-2")}>
        <ProfileHeader
          key={name}
          name={name}
          email={localDesktop ? null : email}
          subtitle={localSubtitle}
          initialsEmail={email}
          fixed={!changes}
          end={changes && <SignOut mailAccount={mailAccount} />}
        />
        {localDesktop && mailAccount && <ConnectedMailRow mail={mailAccount} />}
      </section>
      {browserAlerts && <BrowserAlerts alerts={browserAlerts} />}
      <Group title="Appearance">
        <ThemePicker />
      </Group>
      {localDesktop && localProfiles?.supported && (
        <LocalProfilesSection profiles={localProfiles.profiles} />
      )}
      <Devices />
      {onTheWeb() && <MacAppLine />}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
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
    <div className="flex min-h-[60px] flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3">
      <Icon name="mail" className="flex-none text-ink-2" />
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
            <Face name={profile.name} initials={profileInitial(profile.name)} />
            <span className="flex min-w-[160px] flex-1 flex-col gap-0.5">
              <b className="text-body font-medium text-ink">{profile.name}</b>
              {!profile.isDefault && (
                <span className="text-faint text-ink-3">A workspace of its own</span>
              )}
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
  end,
}: {
  name: string;
  email: string | null;
  subtitle?: string | null;
  initialsEmail?: string | null;
  fixed: boolean;
  /** Sign out, beside who is signed in. */
  end?: ReactNode;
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
    <div data-ui-anchor="name" className="flex flex-wrap items-center gap-4 px-5 py-5">
      <Face
        size="l"
        name={name || (initialsEmail ?? email ?? "")}
        initials={accountInitials(name, initialsEmail ?? email)}
      />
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
            className="peer -ml-2 h-10 min-w-0 flex-1 rounded-paper bg-transparent px-2 font-display text-page-narrow max-[960px]:text-title text-ink outline-none placeholder:font-normal placeholder:text-ink-3 [&:not(:read-only)]:hover:bg-paper-3 focus-visible:bg-paper focus-visible:shadow-[inset_0_0_0_1px_var(--color-hair)]"
          />
          {long && (
            <span id="name-note" className="flex-none text-faint text-ink-3">
              {`Names can be up to ${MAX_NAME} characters.`}
            </span>
          )}
        </span>
        {line && <span className="truncate text-meta text-ink-3">{line}</span>}
      </span>
      {end}
    </div>
  );
}

function BrowserAlerts({ alerts }: { alerts: BrowserAlertsBridge }) {
  const [state, setState] = useState(alerts.state);
  return (
    <Group title="Notifications" anchor="notifications">
      <ul className={ROWS}>
        <Row
          icon="bell"
          title="When Atlas needs you"
          sub="From this browser, while Atlas's tab is open."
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
        <div className={cn(BOX, devices.length > 1 && TWO)}>
          {devices.map((d) => (
            <article
              key={d.id}
              aria-label={d.name}
              className="group flex min-h-[60px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3"
            >
              <Icon name={DEVICE_ICONS[d.kind ?? "desktop"]} className="flex-none text-ink-2" />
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
                <SourceMonitoring connectionId={d.id} quiet />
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
