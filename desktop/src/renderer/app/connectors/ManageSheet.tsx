// Manage a connected app, and the Disconnect confirm.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsSheet.tsx `ManageSheet` and
// `DisconnectSheet`.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  type Connector,
  connectorId,
  CONNECTORS_KEY,
  forgetsWhatItRead,
  needsYou,
  type WhatItRead,
} from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { HEALTH_KEY } from "../../api/health";
import { useConnectorsApi } from "../../api/engine-connectors";
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cap } from "../../lib/words";
import { useMinute } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { ConnectFlow, useLanded, useSignInWait } from "./ConsentSheet";
import { ConnectorActions } from "./ConnectorActions";
import { ConnectorAsks } from "./ConnectorAsks";
import { ConnectorSkills } from "./ConnectorSkills";
import {
  ConnectorMark,
  type Fact,
  FactRows,
  PANEL_BOX,
  PanelGroup,
  SignInProblemNote,
} from "./connector-parts";
import {
  allowed,
  ALWAYS_ASKS,
  blockedProductsLine,
  CONNECTED,
  OPENS,
  type SetupFocus,
  signOutLine,
  setupWords,
  statusOf,
} from "./connector-words";
import { AgreeKeys, noticeOf, NoticeWords, useRecipient } from "./data-notice";
import { ConfirmDisconnect, ManagePanel } from "./manage-panel";
import { OwnAppSaved } from "./OwnAppSetup";
import { SourceMonitoring } from "./SourceMonitoring";
import { useDisconnect } from "./use-disconnect";
import { GitHubRepositories } from "../settings";

const WHEN_BACK = "Atlas hasn't answered yet.";

export function ManageSheet({
  c,
  adding = false,
  focus,
  onDisconnect,
  onClose,
}: {
  c: Connector;
  adding?: boolean;
  focus?: SetupFocus;
  onDisconnect: () => void;
  onClose: () => void;
}) {
  const offline = useOffline();
  const navigator = useNavigator();
  const queries = useQueryClient();
  const [changing, setChanging] = useState(adding);
  const [checking, setChecking] = useState(false);
  const [switching, setSwitching] = useState(false);
  const landed = useLanded(onClose);
  const switchAccount = useSwitchAccount(c);
  const notice = noticeOf(c);
  const checkConnection = async () => {
    if (offline || checking) return;
    setChecking(true);
    await Promise.all([
      queries.invalidateQueries({ queryKey: CONNECTORS_KEY }),
      queries.invalidateQueries({ queryKey: HEALTH_KEY }),
    ]);
    setChecking(false);
    toast(`Checked ${c.name} connection status.`);
  };
  const products = allowed(c);
  const lost = needsYou(c);
  const setup = lost ? null : setupWords(c);
  const signOutText = lost
    ? signOutLine(c)
      ? `${c.name} ${signOutLine(c)}`
      : (c.issue?.problem ?? null)
    : null;
  const helpUrl = lost ? (c.issue?.signOut?.helpUrl ?? null) : null;
  const blockedNote = blockedProductsLine(c);
  const now = useMinute();
  const zone = useRepZone();
  const account = c.identity?.account;
  const facts: Fact[] = [
    // One that waits on the user says so under its name, once.
    ...(setup ? [] : [["check", "Status", statusOf(c, offline, now, zone)] as const]),
    ...(c.status === "on" && c.issue?.note ? [["info", "Note", c.issue.note] as const] : []),
    ...(c.access?.read?.found ? [["search", "Found", c.access.read.found] as const] : []),
    ["eye", "Reads", products ?? cap(c.reads)],
    ...(c.identity?.workspace
      ? [["hash", c.shelf === "crm" ? "CRM account" : "Workspace", c.identity.workspace] as const]
      : []),
    ...(c.identity?.member || account
      ? [["people", "Account", c.identity?.member || account] as const]
      : []),
    ...(c.identity?.connectedBy ? [["key", "Connected by", c.identity.connectedBy] as const] : []),
    ...(c.copy?.mayDraft ? [["doc", "When you ask", c.copy.mayDraft] as const] : []),
    ["lock", "Always asks", ALWAYS_ASKS],
  ];
  const signIn = c.connect?.kind === "signIn" ? c.connect : null;
  const savedOwnApp =
    signIn?.ownApp?.kind === "client" && signIn.ownApp.clientId ? signIn.ownApp : null;
  const opens = OPENS[c.shelf];
  const purpose = c.copy?.purpose || c.what;
  return (
    <ManagePanel
      title={c.name}
      mark={<ConnectorMark c={c} large />}
      status={
        lost
          ? { words: "Needs reconnecting", health: "lost" }
          : setup
            ? { words: account ? `${setup} · ${account}` : setup, health: "setup" }
            : { words: account ? `Connected as ${account}` : CONNECTED, health: "ok" }
      }
      purpose={
        purpose && purpose.trim().toLowerCase() !== (products ?? c.reads ?? "").trim().toLowerCase()
          ? purpose
          : null
      }
      onClose={onClose}
      foot={
        <>
          {c.access?.spine && !switching && (
            <SwitchAccount
              waiting={switchAccount.waiting}
              onSwitch={notice ? () => setSwitching(true) : () => switchAccount.run("keep")}
            />
          )}
          {c.connect && !changing && (
            <Button
              disabled={offline}
              title={offline ? `${WHEN_BACK} Change it when it's back.` : undefined}
              onClick={() => setChanging(true)}
            >
              <Icon name={signIn ? "plus" : "key"} size="xs" />
              {signIn ? "Add account" : "Change how it connects"}
            </Button>
          )}
          <Button
            variant="sever"
            className="order-first mr-auto"
            disabled={offline}
            title={offline ? `${WHEN_BACK} Disconnect when it's back.` : undefined}
            onClick={onDisconnect}
          >
            Disconnect
          </Button>
        </>
      }
    >
      <div className="flex flex-wrap gap-2">
        {opens && !lost && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              onClose();
              navigator.go(opens.section);
            }}
          >
            {opens.label} <Icon name="right" size="xs" />
          </Button>
        )}
        <Button
          variant="ghost"
          size="sm"
          disabled={offline || checking}
          onClick={() => void checkConnection()}
        >
          <Icon name="repeat" size="xs" />
          {checking ? "Checking…" : "Check connection"}
        </Button>
      </div>
      {!changing && c.issue?.signInProblem && <SignInProblemNote problem={c.issue.signInProblem} />}
      {!changing && signOutText && (
        <div
          role="alert"
          className="flex flex-col gap-2 rounded-inset bg-paper-2 p-3 text-meta shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
        >
          <p className="m-0 flex items-start gap-1.5 text-ink">
            <Icon name="info" size="xs" className="mt-[3px] flex-none" /> {signOutText}
          </p>
          {helpUrl && (
            <div>
              <Button variant="ghost" size="sm" onClick={() => window.atlas.links.open(helpUrl)}>
                Open Google Security Checkup
              </Button>
            </div>
          )}
        </div>
      )}
      {!changing && blockedNote && (
        <div
          role="status"
          className="flex items-start gap-1.5 rounded-inset bg-paper-2 p-3 text-meta text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
        >
          <Icon name="info" size="xs" className="mt-[3px] flex-none" />
          <span>{blockedNote}</span>
        </div>
      )}
      {changing && c.connect && (
        <PanelGroup label={signIn ? "Add another account" : "Change how it connects"}>
          {signIn && (
            <p className="m-0 text-meta text-ink-2">
              Sign in with another {signIn.provider} account to add it beside this one.
              {account && ` Signing in again as ${account} changes what Atlas may use there.`}
            </p>
          )}
          <ConnectFlow c={c} how={c.connect} onDone={landed} onBack={() => setChanging(false)} />
        </PanelGroup>
      )}
      {switching && notice && (
        <PanelGroup label="Switch account">
          <SwitchNotice
            c={c}
            waiting={switchAccount.waiting}
            onAgree={(read) => {
              setSwitching(false);
              switchAccount.run(read);
            }}
            onBack={() => setSwitching(false)}
          />
        </PanelGroup>
      )}
      <ConnectorSkills connectorId={connectorId(c)} connected />
      <ConnectorActions connectionId={c.id} />
      <SourceMonitoring connectionId={c.id} />
      <Answers c={c} />
      {c.identity?.connector === "github" && (
        <PanelGroup label="Repositories">
          <Repositories connectionId={c.id} defaultOpen={focus === "repositories"} />
        </PanelGroup>
      )}
      {savedOwnApp && (
        <PanelGroup label="Your OAuth app">
          <OwnAppSaved c={c} app={savedOwnApp} />
        </PanelGroup>
      )}
      <PanelGroup label="Account">
        <FactRows rows={facts} />
      </PanelGroup>
    </ManagePanel>
  );
}

function Repositories({
  connectionId,
  defaultOpen = false,
}: {
  connectionId: string;
  defaultOpen?: boolean;
}) {
  return (
    <GitHubRepositories
      engine={useEngine()}
      connectionId={connectionId}
      defaultOpen={defaultOpen}
    />
  );
}

function Answers({ c }: { c: Connector }) {
  const connectorsApi = useConnectorsApi();
  const queries = useQueryClient();
  const asks = c.connect?.kind === "key" ? (c.connect.asks ?? []) : [];
  if (!asks.length) return null;
  return (
    <PanelGroup label="Its questions" aside="Atlas works by your answers">
      <ConnectorAsks
        asks={asks}
        answers={c.access?.answers ?? {}}
        onSave={async (answers) => {
          await connectorsApi.saveAnswers(c.id, answers);
          toast("Saved.");
          void queries.invalidateQueries({ queryKey: CONNECTORS_KEY });
        }}
      />
    </PanelGroup>
  );
}

function useSwitchAccount(c: Connector) {
  const connectorsApi = useConnectorsApi();
  const landed = useLanded(() => undefined);
  const { waiting, wait } = useSignInWait();
  const run = (read: WhatItRead) => {
    toast(`Pick the ${c.name} account you want Atlas to read. Nothing changes until you do.`);
    wait(
      (signal) => connectorsApi.switchAccount(c.id, signal, read),
      (account) => landed(account ? `Connected as ${account}.` : "Connected."),
      (gaveUp) => {
        if (!gaveUp) toast(`Atlas could not start that sign-in. ${c.name} is unchanged.`);
      },
    );
  };
  return { run, waiting };
}

function SwitchAccount({ waiting, onSwitch }: { waiting: boolean; onSwitch: () => void }) {
  const offline = useOffline();
  return (
    <Button
      disabled={offline || waiting}
      title={offline ? `${WHEN_BACK} Switch when it's back.` : undefined}
      onClick={onSwitch}
    >
      <Icon name="repeat" size="s" />
      Switch account
    </Button>
  );
}

/** Switch account's sign-in, said first for a connector with a notice, as Connect says it, with
 * what to do with what Atlas read from the account it lets go. */
function SwitchNotice({
  c,
  waiting,
  onAgree,
  onBack,
}: {
  c: Connector;
  waiting: boolean;
  onAgree: (read: WhatItRead) => void;
  onBack: () => void;
}) {
  const notice = noticeOf(c);
  const recipient = useRecipient();
  const [read, setRead] = useState<WhatItRead>("keep");
  if (!notice) return null;
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-meta text-ink-2">
        Pick the {notice.provider} account you want Atlas to read instead of{" "}
        {c.identity?.account ?? "this one"}.
      </p>
      <NoticeWords notice={notice} recipient={recipient} />
      {forgetsWhatItRead(c) && (
        <>
          <p className="m-0 text-meta text-ink-2">
            Once you've switched, what should Atlas do with what it already read from{" "}
            {c.identity?.account ?? "this account"}?
          </p>
          <WhatItReadChoice
            label={`What Atlas already read from ${c.identity?.account ?? "this account"}`}
            read={read}
            onChoose={setRead}
          />
        </>
      )}
      <AgreeKeys
        notice={notice}
        recipient={recipient}
        disabled={waiting}
        onAgree={() => onAgree(read)}
        onBack={onBack}
      />
    </div>
  );
}

export function DisconnectSheet({
  c,
  onKeep,
  onGone,
  onAgain,
}: {
  c: Connector;
  onKeep: () => void;
  onGone: () => void;
  onAgain: () => void;
}) {
  const offline = useOffline();
  const { busy, disconnect } = useDisconnect();
  const [read, setRead] = useState<WhatItRead>("keep");
  const forgets = forgetsWhatItRead(c);
  return (
    <ConfirmDisconnect
      name={c.name}
      blocked={offline ? { why: `${WHEN_BACK} Disconnect when it's back.` } : busy ? {} : null}
      going={busy}
      onKeep={onKeep}
      onDisconnect={() => {
        void disconnect(c, onAgain, read).then((ok) => {
          if (ok) onGone();
        });
      }}
    >
      <p className="m-0 text-body">
        {forgets
          ? `Atlas stops reading ${c.name}, and you can connect it again any time.`
          : `Atlas stops reading ${c.name}. Nothing it already read is deleted, and you can connect it again any time.`}
      </p>
      {forgets && (
        <WhatItReadChoice label="What Atlas already read" read={read} onChoose={setRead} />
      )}
      {c.access?.spine && (
        <p className="m-0 text-body">
          It's your only email: until you connect one again, Atlas can't look for work in your inbox
          or calendar.
        </p>
      )}
      <p className="m-0 text-faint text-ink-3">
        Atlas stays signed in with your chats and other apps.
      </p>
      <p className="m-0 text-faint text-ink-3">
        Its sign-in or key is deleted from Atlas at once; connecting it again means signing in or
        adding the key again.
      </p>
    </ConfirmDisconnect>
  );
}

const WHAT_IT_READ: readonly (readonly [value: WhatItRead, name: string, line: string])[] = [
  ["keep", "Keep it", "What Atlas read stays, so it still knows it if you connect again."],
  [
    "delete",
    "Delete it",
    "Atlas also deletes what it kept from this account: the changes it noticed in your mail, calendar and files, the passages it quoted, and the meetings it didn't record, with their briefs. Your chats, People and memory stay; Forget everything in Settings › Privacy deletes those. What the AI and other companies already got stays with them, under their own terms.",
  ],
];

function WhatItReadChoice({
  label,
  read,
  onChoose,
}: {
  label: string;
  read: WhatItRead;
  onChoose: (read: WhatItRead) => void;
}) {
  return (
    <ul role="radiogroup" aria-label={label} className={PANEL_BOX}>
      {WHAT_IT_READ.map(([value, name, line]) => (
        <li key={value}>
          <button
            type="button"
            role="radio"
            aria-checked={read === value}
            onClick={() => onChoose(value)}
            className="flex w-full items-start gap-3 px-4 py-3 text-left"
          >
            <span className="flex min-w-0 flex-1 flex-col gap-0.5">
              <b className="text-meta font-medium text-ink">{name}</b>
              <span className="text-faint text-ink-3">{line}</span>
            </span>
            <span className="grid size-4 flex-none place-items-center">
              {read === value && <Icon name="check" size="s" />}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
