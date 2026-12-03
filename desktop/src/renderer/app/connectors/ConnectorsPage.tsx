// Connectors (ESO-429's design; old Atlas apps/desktop/src/renderer/views/atlas/
// ConnectorsScreen.tsx, old Atlas ADR-447, ADR-2156): what Atlas can see. Its title, a line of how
// many apps are connected and how many need the user, and "Add a custom connector" at the right.
// Then, top to bottom: a banner for each app or custom connection that stopped working, with its
// fix; Connected, each connected app and custom connection a card with Manage; Add an app, every
// app to add under one search and a row of section keys; and the files the user can hand Atlas
// directly. Every Connect opens a drawer that
// says what Atlas will read, do when asked and never do before the user signs in or pastes a key;
// a tool is never drawn connected until Atlas says it is. A link naming a tool opens its drawer:
// Manage for one that is connected, its consent otherwise; one opened for another account
// (`ADD_ACCOUNT`, a chat's Connect card naming the account the work needs) opens Manage already on
// Add another account. A link naming a kind opens Add an app on that section. The tiles are the
// engine's connectors and the user's connections to them, each app once, then those Atlas reaches
// without a sign-in or key (the apps on this Mac, the Obsidian vault, public research), with their
// own Manage panel (`LocalManage`).
import type { McpConnectionView, McpPresetView } from "../../../contract/generated";
import { McpSetup } from "./McpSetup";
import {
  AddCustomConnector,
  type CustomSheet,
  CustomReadFailed,
  CustomSheets,
  reconnecting,
} from "./CustomMcp";
import {
  customLost,
  matchesMcpConnection,
  useCustomMcp,
  useMcpCatalog,
} from "../../api/custom-mcp";
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { type Connector, needsYou, useConnectors } from "../../api/connectors";
import { type LineAct, Page, ReadFailed, Skeleton } from "../../components/page";
import { useConnectorsStore } from "../../store/connectors";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { LineAsk } from "../page-ask/LineAsk";
import { connectorsAsk, type PageAskSpec } from "../page-ask/page-asks";
import { useScreenMeta } from "../shell/screen-meta";
import { AddAnApp, type SectionPick, sectionOf } from "./AddAnApp";
import { cardKey, ConnectedList, labelOf, showConnectedCard } from "./ConnectedList";
import { ConsentSheet } from "./ConsentSheet";
import {
  connectedCount,
  lostIds,
  connectedRows,
  countsLine,
  matches,
  reads,
  toAdd,
} from "./connector-words";
import { LocalManage } from "./LocalManage";
import { LostBanners } from "./LostBanners";
import { useLocalConnectors } from "../../api/local-connectors";
import { NeedsTheApp } from "../../components/needs-the-app";
import { onTheWeb } from "../../lib/platform";
import { DisconnectSheet, ManageSheet } from "./ManageSheet";
import { OtherWaysIn } from "./OtherWaysIn";

/** The tab a link opens a connector on to add another account of it: Manage on Add another account
 * (Change how it connects, for an app that takes a key). */
export const ADD_ACCOUNT = "add-account";

/** The drawer open: a connector's consent (Manage once it is connected, unless the consent's own
 * key left a step to show), its Manage, its Manage
 * already on Add another account (`ADD_ACCOUNT`), or the Disconnect confirm. */
type Sheet = { id: string; mode: "connect" | "manage" | "disconnect" | "add" } | null;

export function ConnectorsPage() {
  useScreenMeta({ crumbs: [["Connectors"]] });
  const read = useConnectors();
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const offline = useOffline();
  const custom = useCustomMcp();
  const catalog = useMcpCatalog();
  const held = useStore(useConnectorsStore().$held);
  const presets = catalog.data?.presets ?? [];
  const [preset, setPreset] = useState<McpPresetView | null>(null);
  const adding = nav.tab === ADD_ACCOUNT;
  // The app or connection a link names, read once as the page opens: an app's drawer opens at
  // once, a custom connection's (a lost one's card links its own) once the custom list has it.
  const [linked] = useState(nav.id);
  const [sheet, setSheet] = useState<Sheet>(
    linked ? { id: linked, mode: adding ? "add" : "connect" } : null,
  );
  // The section Add an app shows: the one picked, else the one a link named, else All.
  const [picked, setPicked] = useState<SectionPick>(() =>
    sectionOf(nav.view?.shelf ?? (adding ? null : nav.tab)),
  );
  const [pickedCustom, pickCustom] = useState<CustomSheet>(null);
  // The linked custom connection's drawer shows until the user picks another or closes it.
  const [showsLinked, setShowsLinked] = useState(true);
  const setCustomSheet = (next: CustomSheet) => {
    setShowsLinked(false);
    pickCustom(next);
  };
  const [find, setFind] = useState("");
  const again = useAgain(setSheet);
  const pick = (next: SectionPick) => {
    setPicked(next);
    navigator.remember({ ...navigator.$nav.get().view, shelf: next });
  };
  const local = useLocalConnectors();
  const list = [...(read.data?.connectors ?? []), ...local];
  const shelves = read.data?.shelves ?? [];
  const need = list.filter(needsYou);
  const connected = connectedRows(list);
  const customs = custom.data?.connections ?? [];
  const lostCustom = customs.filter(customLost);
  const linkedCustom = showsLinked ? customs.find((c) => c.id === linked) : undefined;
  const customSheet: CustomSheet =
    pickedCustom ??
    (linkedCustom
      ? customLost(linkedCustom)
        ? reconnecting(linkedCustom)
        : { kind: "manage", id: linkedCustom.id }
      : null);
  const count = connectedCount(list, customs);
  const addRows = list.filter((c) => toAdd(c) && matches(c, shelves, find));
  // What the search finds already connected, pointed to in Connected rather than said missing.
  const foundConnected = find.trim()
    ? [
        ...connected
          .filter((c) => matches(c, shelves, find))
          .map((c) => ({ key: cardKey(c), name: labelOf(c, connected) })),
        ...customs
          .filter((connection) => matchesMcpConnection({ connection, find, presets }))
          .map((c) => ({ key: cardKey(c), name: c.name })),
      ]
    : [];
  const open = (c: Connector) => setSheet({ id: c.id, mode: "connect" });
  return (
    <Page
      title="Connectors"
      icon="plug"
      right={<AddCustomConnector />}
      // The line says what is connected and what needs the user. A failed read says so once,
      // where the cards would be (R29): no line above it.
      line={
        read.isError && !local.length ? undefined : (
          <ConnectorsLine
            list={list}
            custom={customs}
            loading={read.isPending}
            failed={read.isError}
            offline={offline}
            spec={connectorsAsk({
              on: list.filter((c) => c.status === "on").map((c) => c.name),
              need: [...need, ...lostCustom].map((c) => c.name),
            })}
            onOpen={open}
            onRetry={() => void read.refetch()}
          />
        )
      }
    >
      {read.isPending ? (
        <Skeleton rows={9} height={56} columns={3} />
      ) : read.isError && !local.length ? (
        <ReadFailed
          what="your connectors"
          busy={read.isFetching}
          onRetry={() => void read.refetch()}
        />
      ) : (
        <>
          {onTheWeb() && (
            <NeedsTheApp>
              iMessage, Apple Notes, your Mac&apos;s files and Obsidian connect in the Atlas app on
              your computer.
            </NeedsTheApp>
          )}
          <LostBanners
            lost={need.filter((c) => held[c.id] === undefined)}
            custom={lostCustom}
            offline={offline}
            onReconnect={open}
            onReconnectCustom={(c) => setCustomSheet(reconnecting(c))}
          />
          {count > 0 && (
            <section
              aria-label="Connected"
              data-ui-anchor="connected"
              className="@container flex flex-col gap-2.5"
            >
              <h2 className="m-0 text-row font-medium">
                Connected <span className="font-normal text-ink-3 tabular-nums">{count}</span>
              </h2>
              <ConnectedList
                rows={connected}
                custom={customs}
                presets={presets}
                offline={offline}
                onManage={(c) => setSheet({ id: c.id, mode: "manage" })}
                onManageCustom={(c) => setCustomSheet({ kind: "manage", id: c.id })}
              />
            </section>
          )}
          {/* Outside Connected, so it shows when nothing else is connected too. */}
          {custom.isError && <CustomReadFailed onRetry={() => void custom.refetch()} />}
          <AddAnApp
            list={list}
            rows={addRows}
            find={find}
            onFind={setFind}
            offline={offline}
            presets={presets}
            catalogFailed={catalog.isError}
            onRetryCatalog={() => void catalog.refetch()}
            onConnectPreset={setPreset}
            picked={picked}
            onPick={pick}
            onConnect={open}
            connected={foundConnected}
            onShowConnected={showConnectedCard}
          />
        </>
      )}
      <OtherWaysIn />
      {preset && (
        <McpSetup target={{ kind: "new-preset", preset }} onClose={() => setPreset(null)} />
      )}
      <CustomSheets sheet={customSheet} onSheet={setCustomSheet} />
      <Sheets list={list} sheet={sheet} onSheet={setSheet} onAgain={again} />
    </Page>
  );
}

/** Opens a connector's consent again from a toast that outlives the page: here while the page is
 * open, else by coming back to it. */
function useAgain(setSheet: (sheet: Sheet) => void) {
  const navigator = useNavigator();
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  return (id: string) => {
    if (mounted.current) setSheet({ id, mode: "connect" });
    else navigator.go("connectors", { id });
  };
}

/** The drawer open, if any. */
function Sheets({
  list,
  sheet,
  onSheet,
  onAgain,
}: {
  list: readonly Connector[];
  sheet: Sheet;
  onSheet: (sheet: Sheet) => void;
  onAgain: (id: string) => void;
}) {
  // ESO-780: a key's step left after Connect (callback URL, token, its asks) keeps its consent.
  const [held, hold] = useState<Sheet>(null);
  // A link names a connector ("google"): once connected, that is its first connection's tile.
  const c =
    sheet &&
    (list.find((one) => one.id === sheet.id) ?? list.find((one) => one.connector === sheet.id));
  if (!sheet || !c) return null;
  const close = () => onSheet(null);
  if (c.local) return <LocalManage c={c} local={c.local} onClose={close} />;
  if (sheet.mode === "disconnect") {
    return (
      <DisconnectSheet
        c={c}
        onKeep={() => onSheet({ id: c.id, mode: "manage" })}
        onGone={close}
        onAgain={() => onAgain(c.connector ?? c.id)}
      />
    );
  }
  // Adding another account needs one there: else it is the app's own consent.
  if (sheet.mode === "manage" || (c.status === "on" && held !== sheet)) {
    return (
      <ManageSheet
        c={c}
        adding={sheet.mode === "add"}
        onDisconnect={() => onSheet({ id: c.id, mode: "disconnect" })}
        onClose={close}
      />
    );
  }
  return <ConsentSheet c={c} onDone={close} onClose={close} onStepLeft={() => hold(sheet)} />;
}

/** The line: how many are connected and how many of them need the user, in the number Connected's
 * heading shows; with nothing connected that reads, what to connect first. What stopped, and its
 * fix, is each lost app's banner under it. */
function ConnectorsLine({
  list,
  custom,
  loading,
  failed,
  offline,
  spec,
  onOpen,
  onRetry,
}: {
  list: readonly Connector[];
  custom: readonly McpConnectionView[];
  loading: boolean;
  failed: boolean;
  offline: boolean;
  spec: PageAskSpec;
  onOpen: (c: Connector) => void;
  onRetry: () => void;
}) {
  const say = (text: ReactNode, acts: readonly LineAct[] = []) => (
    <LineAsk text={text} acts={acts} spec={spec} />
  );
  // Said, it opens the drawer at once, as clicked; signing in there stays the user's own.
  const opening = (label: string, c: Connector): LineAct => ({
    label,
    run: () => onOpen(c),
    primary: true,
    effect: "goes",
    doing: `Opening ${c.name}`,
  });
  if (failed) {
    return say("Atlas can't reach your connectors right now, so it can't say what is connected.", [
      { label: "Try again", run: onRetry },
    ]);
  }
  if (loading) return say("Reading what Atlas is connected to.");
  if (list.length === 0 && custom.length === 0) return say("Atlas lists nothing to connect yet.");
  const count = connectedCount(list, custom);
  const need = lostIds(list, custom).length;
  const counts = count > 0 ? countsLine(count, need) : "Nothing is connected yet.";
  // Browsing through this Mac reads nothing, so alone it leaves the line asking for an app.
  if (need === 0 && custom.length === 0 && !list.some((c) => c.status === "on" && reads(c))) {
    const firstMail = list.find(
      (c) => c.status === "off" && ["google", "microsoft"].includes(c.connector ?? c.id),
    );
    if (!firstMail) {
      return say(
        `${counts} Add the apps you sell with below: Atlas reads them, and drafts what you ask.`,
      );
    }
    return say(
      `${counts} Start with your email: Atlas reads it, and sends or drafts what you ask.`,
      [opening("Connect", firstMail)],
    );
  }
  return say(
    offline
      ? `${counts} Atlas hasn't answered yet: what it reads catches up once it's back.`
      : counts,
  );
}
