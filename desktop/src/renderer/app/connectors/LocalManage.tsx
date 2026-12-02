// The Manage panel of a connector Atlas reaches without a sign-in or key (old Atlas apps/desktop/
// src/renderer/views/atlas/ConnectorsSheet.tsx's Mac bridge panel; old Atlas ADR-2156): the
// built-in apps' panel (`manage-panel.tsx`), as an app on this Mac's (`MacManage`) and a custom
// connector's wear it. Its head: the mark, the name and its status (`localStatus`). Then What Atlas
// can do there, its own settings in their group, and What Atlas reads. Browsing through this Mac
// is one switch beside what the user lends; the Obsidian vault is chosen, changed or disconnected
// (a red Disconnect that asks first); a public research source turns on or off; public feeds are
// added and removed. Turning a source on or off, choosing a first vault and disconnecting it close
// the panel with a toast, as connecting does; Browsing's switch, Change vault and the feeds keep it
// open. The same panel is its Connect from Add an app.
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import type { ObsidianConnectionState } from "../../../contract/generated";
import { type Connector, type LocalConnector } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import {
  MAC_ROUTE_KEY,
  PUBLIC_FEEDS_KEY,
  PUBLIC_SOURCES_KEY,
  switchable,
  VAULT_KEY,
} from "../../api/local-connectors";
import { DrawerField } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { useNow } from "../../lib/use-now";
import { cap } from "../../lib/words";
import { useOffline } from "../../store/reach";
import {
  ConnectorMark,
  type Fact,
  FactRows,
  OFFLINE,
  PANEL_BOX,
  PanelGroup,
  Problem,
} from "./connector-parts";
import { localRowStatus, localStatus, readWhen } from "./connector-words";
import { MacManage } from "./MacManage";
import { ConfirmDisconnect, ManagePanel } from "./manage-panel";
import { useChange } from "./use-change";

export function LocalManage({
  c,
  local,
  onClose,
}: {
  c: Connector;
  local: LocalConnector;
  onClose: () => void;
}) {
  switch (local.kind) {
    case "mac":
      return <MacManage c={c} app={local.app} onClose={onClose} />;
    case "route":
      return <RouteManage c={c} on={local.on} onClose={onClose} />;
    case "vault":
      return <VaultManage c={c} state={local.state} onClose={onClose} />;
    case "public":
      return <PublicManage c={c} why={local.source.problem ?? null} onClose={onClose} />;
    case "feeds":
      return <FeedsManage c={c} read={local.read} onClose={onClose} />;
  }
}

/** The panel each of them wears: its head, What Atlas can do, its own groups (`children`), What
 * Atlas reads, what went wrong, and its foot. */
function LocalPanel({
  c,
  problem,
  foot,
  onClose,
  children,
}: {
  c: Connector;
  problem: string | null;
  foot?: ReactNode;
  onClose: () => void;
  children?: ReactNode;
}) {
  const offline = useOffline();
  const clock = useNow(60_000);
  const facts: Fact[] = [
    ["check", "Status", localRowStatus(c, offline, new Date(clock))],
    ["eye", "Reads", cap(c.reads)],
  ];
  return (
    <ManagePanel
      title={c.name}
      mark={<ConnectorMark c={c} large />}
      status={localStatus(c, offline)}
      onClose={onClose}
      foot={foot}
    >
      <PanelGroup label="What Atlas can do">
        <p className="m-0 text-body">{c.purpose || c.what}</p>
      </PanelGroup>
      {children}
      <PanelGroup label="What Atlas reads">
        <FactRows rows={facts} />
      </PanelGroup>
      <Problem text={problem} />
    </ManagePanel>
  );
}

/** A note of what holds it back, in the third ink. */
function Note({ children }: { children: ReactNode }) {
  return (
    <p role="status" className="m-0 flex items-start gap-1.5 text-faint text-ink-3">
      <Icon name="info" size="xs" className="mt-[3px] flex-none" /> {children}
    </p>
  );
}

/** Routing the cloud computer's browsing through this Mac: one switch, and what the user lends. */
function RouteManage({ c, on, onClose }: { c: Connector; on: boolean; onClose: () => void }) {
  const queries = useQueryClient();
  const { busy, problem, run } = useChange("Atlas couldn't change that on this Mac. Try again.");
  const flip = () =>
    void run(
      () => window.atlas.mac.switchRoute(!on),
      (now) => {
        queries.setQueryData(MAC_ROUTE_KEY, now);
        toast(now ? "Browsing goes through this Mac." : "Browsing is back on the cloud.");
      },
    );
  return (
    <LocalPanel c={c} problem={problem} onClose={onClose}>
      <PanelGroup label="Browsing">
        <div className={PANEL_BOX}>
          <div className="flex items-center justify-between gap-3 px-4 py-3">
            <span className="text-body text-ink">{ROUTE_SWITCH}</span>
            <Switch on={on} disabled={busy} onFlip={flip} label={ROUTE_SWITCH} />
          </div>
        </div>
        <p className="m-0 text-meta text-ink-2">
          Sites will see this Mac's internet address instead of the cloud's, and every sign-in, form
          and failed check Atlas makes comes from it. Pages load more slowly while it's on, and
          every page Atlas loads uses this Mac's upload. Because sites see this Mac's country, they
          may show another language, currency or prices. Atlas only reaches public websites this
          way, never your home or office network or this Mac itself.
        </p>
      </PanelGroup>
    </LocalPanel>
  );
}

const ROUTE_SWITCH = "Route the cloud computer's browsing through this Mac";

/** The Obsidian vault on this computer, chosen in the system's folder picker. */
function VaultManage({
  c,
  state,
  onClose,
}: {
  c: Connector;
  state: ObsidianConnectionState;
  onClose: () => void;
}) {
  const queries = useQueryClient();
  const { busy, problem, run } = useChange(
    "Atlas couldn't change the vault connection. Check the folder's access and try again.",
  );
  const [removing, setRemoving] = useState(false);
  const on = state.connected;
  const change = (operation: "connect" | "disconnect") =>
    void run(
      () => window.atlas.obsidian[operation](),
      (next) => {
        queries.setQueryData(VAULT_KEY, next);
        if (operation === "disconnect") {
          toast("Obsidian is disconnected.");
          onClose();
        } else if (next.connected && !next.problem) {
          toast(`Atlas reaches ${next.vault ?? "your vault"}.`);
          // A changed vault shows in its group; a first one closes the panel, as connecting does.
          if (!on) onClose();
        }
      },
    );
  if (removing) {
    return (
      <ConfirmDisconnect
        name={c.name}
        blocked={busy ? {} : null}
        going={busy}
        onKeep={() => setRemoving(false)}
        onDisconnect={() => change("disconnect")}
      >
        <p className="m-0 text-body">
          Atlas stops looking up and editing notes in {state.vault ?? "your vault"}. Nothing in the
          vault changes.
        </p>
        <p className="m-0 text-faint text-ink-3">You can choose it again any time.</p>
        <Problem text={problem} />
      </ConfirmDisconnect>
    );
  }
  return (
    <LocalPanel
      c={c}
      problem={problem ?? state.problem}
      onClose={onClose}
      foot={
        on ? (
          <Button
            variant="sever"
            className="ml-auto"
            disabled={busy}
            onClick={() => setRemoving(true)}
          >
            Disconnect
          </Button>
        ) : (
          <Button variant="primary" disabled={busy} onClick={() => change("connect")}>
            Choose your vault
          </Button>
        )
      }
    >
      {on && (
        <PanelGroup
          label="Vault"
          action={
            <Button variant="ghost" size="sm" disabled={busy} onClick={() => change("connect")}>
              <Icon name="folder" size="xs" />
              Change vault
            </Button>
          }
        >
          <FactRows rows={[["folder", "Folder", state.vault ?? "None chosen"]]} />
        </PanelGroup>
      )}
    </LocalPanel>
  );
}

/** A public research source: no account or key, switched for this Profile. */
function PublicManage({
  c,
  why,
  onClose,
}: {
  c: Connector;
  why: string | null;
  onClose: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const source = switchable(c.id);
  const { busy, problem, run } = useChange(`Atlas couldn't change ${c.name}. Try again.`);
  const turn = (enabled: boolean) => {
    if (!source) return;
    void run(
      () => engine.once("research.enable", { source, enabled }),
      (result) => {
        queries.setQueryData(PUBLIC_SOURCES_KEY, result);
        toast(`${c.name} is ${enabled ? "on" : "off"}.`);
        onClose();
      },
    );
  };
  const on = c.status === "on";
  const waits = busy || offline;
  const title = offline ? OFFLINE : undefined;
  return (
    <LocalPanel
      c={c}
      problem={problem}
      onClose={onClose}
      foot={
        source &&
        c.status !== "unavailable" &&
        (on ? (
          <Button disabled={waits} title={title} onClick={() => turn(false)}>
            Turn off {c.name}
          </Button>
        ) : (
          <Button variant="primary" disabled={waits} title={title} onClick={() => turn(true)}>
            Turn on {c.name}
          </Button>
        ))
      }
    >
      {c.status === "unavailable" && why && <Note>{why}</Note>}
    </LocalPanel>
  );
}

/** The public RSS and Atom feeds the user adds, each read on their cloud computer. */
function FeedsManage({
  c,
  read,
  onClose,
}: {
  c: Connector;
  read: Extract<LocalConnector, { kind: "feeds" }>["read"];
  onClose: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const clock = useNow(60_000);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const { busy, problem, run } = useChange(
    "Atlas couldn't change your feeds. Use a public HTTPS address without a password or token, then try again.",
  );
  const add = (event: FormEvent) => {
    event.preventDefault();
    const named = name.trim();
    void run(
      () => engine.once("research.feed_add", { name: named, url: url.trim() }),
      () => {
        setName("");
        setUrl("");
        toast(`Added ${named}.`);
        void queries.invalidateQueries({ queryKey: PUBLIC_FEEDS_KEY });
      },
    );
  };
  const remove = (id: string) =>
    void run(
      () => engine.once("research.feed_remove", { feed_id: id }),
      (result) => queries.setQueryData(PUBLIC_FEEDS_KEY, result),
    );
  const now = new Date(clock);
  return (
    <LocalPanel c={c} problem={problem} onClose={onClose}>
      {!read.available && (
        <Note>Set up the cloud computer before Atlas reads or watches these feeds.</Note>
      )}
      <PanelGroup label="Your feeds">
        {read.feeds.length > 0 && (
          <ul aria-label="Feeds Atlas reads" className={PANEL_BOX}>
            {read.feeds.map((feed) => (
              <li key={feed.id} className="flex items-start gap-3 px-4 py-3">
                <div className="min-w-0 flex-1 text-meta">
                  <b className="font-medium">{feed.name}</b>
                  <p className="m-0 truncate text-ink-3" title={feed.url}>
                    {feed.url}
                  </p>
                  <p className="m-0 text-faint text-ink-3">
                    {feed.observed_at ? cap(readWhen(feed.observed_at, now)) : "Not read yet"}
                  </p>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={busy || offline}
                  aria-label={`Remove ${feed.name} feed`}
                  onClick={() => remove(feed.id)}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        )}
        <form onSubmit={add} className="flex flex-col gap-3">
          <DrawerField
            label="Feed name"
            value={name}
            maxLength={100}
            onChange={(event) => setName(event.target.value)}
          />
          <DrawerField
            label="Public HTTPS feed address"
            value={url}
            maxLength={2048}
            placeholder="https://"
            onChange={(event) => setUrl(event.target.value)}
          />
          <div className="flex">
            <Button
              type="submit"
              variant="primary"
              disabled={busy || offline || !name.trim() || !url.trim()}
              title={offline ? OFFLINE : undefined}
            >
              <Icon name="plus" size="xs" />
              Add feed
            </Button>
          </div>
        </form>
      </PanelGroup>
    </LocalPanel>
  );
}
