// Manage a connected app, and the Disconnect confirm (ESO-429's panel; old Atlas apps/desktop/src/
// renderer/views/atlas/ConnectorsSheet.tsx `ManageSheet`, `forgetsWhat`, `DisconnectSheet`,
// ConnectorsData.ts `switchAccount`; old Atlas ADR-298, ADR-525, ADR-1782). Its head: the app's
// logo, name, whether it reads and as whom. Then each in its own group: what Atlas can do there and
// when it asks first, what it watches, the user's answers to what it asks (changed here), the
// GitHub repositories it may use, and the account's facts. Its foot: Switch account for the user's
// one mailbox, another account of the same app (or a new key), and Disconnect, behind a confirm
// that says what stops, what goes and what stays, Keep first. The frame is `manage-panel.tsx`'s,
// which a custom connector's and a Mac app's Manage wear too.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { type Connector, CONNECTORS_KEY, needsYou } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { useSources } from "../../api/sources";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cap } from "../../lib/words";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { ConnectFlow, useLanded, useSignInWait } from "./ConsentSheet";
import { ConnectorActions } from "./ConnectorActions";
import { ConnectorAsks } from "./ConnectorAsks";
import {
  ConnectorMark,
  type Fact,
  FactRows,
  PanelGroup,
  SignInProblemNote,
} from "./connector-parts";
import { allowed, ALWAYS_ASKS, HELD_FOR, OPENS, statusOf } from "./connector-words";
import { ConfirmDisconnect, ManagePanel } from "./manage-panel";
import { SourceMonitoring } from "./SourceMonitoring";
import { useDisconnect } from "./use-disconnect";
import { GitHubRepositories } from "../settings";

const WHEN_BACK = "Atlas hasn't answered yet.";

export function ManageSheet({
  c,
  adding = false,
  onDisconnect,
  onClose,
}: {
  c: Connector;
  /** Opened to add another account (a chat's Connect card for the one the work needs). */
  adding?: boolean;
  onDisconnect: () => void;
  onClose: () => void;
}) {
  const offline = useOffline();
  const navigator = useNavigator();
  const [changing, setChanging] = useState(adding);
  const landed = useLanded(onClose);
  const products = allowed(c);
  const lost = needsYou(c);
  const facts: Fact[] = [
    // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
    ["check", "Status", statusOf(c, offline, new Date())],
    ...(c.status === "on" && c.note ? [["info", "Note", c.note] as const] : []),
    ...(c.found ? [["spark", "Found", c.found] as const] : []),
    // What it reads is what the user allowed, where they chose; never the app's whole list beside
    // a shorter one (round 8 sweep: "Reads" listed eight services and "Allowed" four).
    ["eye", "Reads", products ?? cap(c.reads)],
    ...(c.workspace
      ? [["hash", c.shelf === "crm" ? "CRM account" : "Workspace", c.workspace] as const]
      : []),
    ...(c.member || c.account ? [["people", "Account", c.member || c.account] as const] : []),
    ...(c.connectedBy ? [["key", "Connected by", c.connectedBy] as const] : []),
    // The same promises its consent made.
    ...(c.mayDraft ? [["doc", "When you ask", c.mayDraft] as const] : []),
    ["lock", "Always asks", ALWAYS_ASKS],
  ];
  const signIn = c.connect?.kind === "signIn" ? c.connect : null;
  const opens = OPENS[c.shelf];
  const purpose = c.purpose || c.what;
  return (
    <ManagePanel
      title={c.name}
      mark={<ConnectorMark c={c} large />}
      status={{
        lost,
        words: lost ? "Needs reconnecting" : c.account ? `Reading ${c.account}` : "Reading",
      }}
      // Its one line, unless it only says again what Reads says below.
      purpose={
        purpose && purpose.trim().toLowerCase() !== (products ?? c.reads ?? "").trim().toLowerCase()
          ? purpose
          : null
      }
      onClose={onClose}
      foot={
        <>
          {c.spine && <SwitchAccount c={c} />}
          {c.connect && !changing && (
            <Button
              disabled={offline}
              title={offline ? `${WHEN_BACK} Change it when it's back.` : undefined}
              onClick={() => setChanging(true)}
            >
              <Icon name={signIn ? "plus" : "key"} size="xs" />
              {signIn ? "Add another account" : "Change how it connects"}
            </Button>
          )}
          <Button
            variant="sever"
            className="ml-auto"
            disabled={offline}
            title={offline ? `${WHEN_BACK} Disconnect when it's back.` : undefined}
            onClick={onDisconnect}
          >
            Disconnect
          </Button>
        </>
      }
    >
      {/* Where its work shows (the Calendar for a mailbox), while it reads. */}
      {opens && !lost && (
        <div className="flex">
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
        </div>
      )}
      {!changing && c.signInProblem && <SignInProblemNote problem={c.signInProblem} />}
      {changing && c.connect && (
        <PanelGroup label={signIn ? "Add another account" : "Change how it connects"}>
          {signIn && (
            <p className="m-0 text-meta text-ink-2">
              Sign in with another {signIn.provider} account to add it beside this one.
              {c.account && ` Signing in again as ${c.account} changes what Atlas may use there.`}
            </p>
          )}
          <ConnectFlow c={c} how={c.connect} onDone={landed} />
        </PanelGroup>
      )}
      <ConnectorActions connectionId={c.id} />
      <SourceMonitoring connectionId={c.id} />
      <Answers c={c} />
      {c.connector === "github" && (
        <PanelGroup label="Repositories">
          <Repositories connectionId={c.id} />
        </PanelGroup>
      )}
      <PanelGroup label="Account">
        <FactRows rows={facts} />
      </PanelGroup>
    </ManagePanel>
  );
}

/** The GitHub repositories the user lets Atlas use in this account. */
function Repositories({ connectionId }: { connectionId: string }) {
  return <GitHubRepositories engine={useEngine()} connectionId={connectionId} />;
}

/** What the connector asks once connected, answered as the user last did, changed on Save. */
function Answers({ c }: { c: Connector }) {
  const sources = useSources();
  const queries = useQueryClient();
  const asks = c.connect?.kind === "key" ? (c.connect.asks ?? []) : [];
  if (!asks.length) return null;
  return (
    <PanelGroup label="Its questions" aside="Atlas works by your answers">
      <ConnectorAsks
        asks={asks}
        answers={c.answers ?? {}}
        onSave={async (answers) => {
          await sources.saveAnswers(c.id, answers);
          toast("Saved.");
          void queries.invalidateQueries({ queryKey: CONNECTORS_KEY });
        }}
      />
    </PanelGroup>
  );
}

/** Point the mail at another account: nothing is revoked, the old sign-in keeps reading until a new
 * one lands, and a chooser the user abandons changes nothing. */
function SwitchAccount({ c }: { c: Connector }) {
  const sources = useSources();
  const offline = useOffline();
  const landed = useLanded(() => undefined);
  const { waiting, wait } = useSignInWait();
  const run = () => {
    toast(`Pick the ${c.name} account you want Atlas to read. Nothing changes until you do.`);
    wait(
      (signal) => sources.switchAccount(c.id, signal),
      (account) => landed(account ? `Connected as ${account}.` : "Connected."),
      (gaveUp) => {
        if (!gaveUp) toast(`Atlas could not start that sign-in. ${c.name} is unchanged.`);
      },
    );
  };
  return (
    <Button
      disabled={offline || waiting}
      title={offline ? `${WHEN_BACK} Switch when it's back.` : undefined}
      onClick={run}
    >
      <Icon name="repeat" size="s" />
      Switch account
    </Button>
  );
}

/** The confirm: what stops, what goes and what stays, Keep first. */
export function DisconnectSheet({
  c,
  onKeep,
  onGone,
  onAgain,
}: {
  c: Connector;
  onKeep: () => void;
  onGone: () => void;
  /** Second thoughts, from the toast: its consent again. */
  onAgain: () => void;
}) {
  const offline = useOffline();
  const { disconnect } = useDisconnect();
  return (
    <ConfirmDisconnect
      name={c.name}
      blocked={offline ? { why: `${WHEN_BACK} Disconnect when it's back.` } : null}
      onKeep={onKeep}
      onDisconnect={() => {
        disconnect(c, onAgain);
        onGone();
      }}
    >
      <p className="m-0 text-body">
        Atlas stops reading {c.name}. Nothing it already read is deleted, and you can connect it
        again any time.
      </p>
      {c.spine && (
        <p className="m-0 text-body">
          It's your only email: until you connect one again, Atlas can't look for work in your inbox
          or calendar.
        </p>
      )}
      <p className="m-0 text-faint text-ink-3">
        Its sign-in or key is deleted from Atlas {HELD_FOR} after you press Disconnect, unless you
        undo it; after that, connecting it again means signing in or adding the key again.
      </p>
    </ConfirmDisconnect>
  );
}
