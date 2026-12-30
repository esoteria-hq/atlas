// Connectors inside Plugins, along one lane: what is connected, then what can be, by its kind, then
// the files a user hands Atlas themselves. An app that connects stays where it was pressed.
import { useStore } from "@nanostores/react";
import { useEffect, useRef, useState } from "react";
import type { McpConnectionView, McpPresetView } from "../../../contract/generated";
import {
  ADD_ACCOUNT,
  type Connector,
  connectorId,
  needsYou,
  useConnectors,
} from "../../api/connectors";
import {
  customLost,
  matchesMcpConnection,
  useCustomMcp,
  useMcpCatalog,
} from "../../api/custom-mcp";
import { useLocalConnectors } from "../../api/local-connectors";
import { NeedsTheApp } from "../../components/needs-the-app";
import { AtlasLine, Empty, ReadFailed, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useSaid } from "../../components/say";
import { onTheWeb } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { AddAnApp, addGroups, asCards, stopOf } from "./AddAnApp";
import { cardKey, CONNECTED_STOP, ConnectedList, WAITING_STOP } from "./ConnectedList";
import { CATEGORIES } from "./connector-categories";
import { ConsentSheet } from "./ConsentSheet";
import {
  connectedCount,
  connectedRows,
  countsLine,
  lostIds,
  setupIds,
  matches,
  reads,
  type SetupFocus,
  toAdd,
} from "./connector-words";
import { CustomReadFailed, type CustomSheet, CustomSheets, reconnecting } from "./CustomMcp";
import { LocalManage } from "./LocalManage";
import { Lane, LaneHead, toFirstFound } from "./Lane";
import { DisconnectSheet, ManageSheet } from "./ManageSheet";
import { McpSetup } from "./McpSetup";
import { OtherWaysIn, useWaysInShown, WAYS_STOP } from "./OtherWaysIn";

type Sheet = {
  id: string;
  mode: "connect" | "manage" | "disconnect" | "add";
  focus?: SetupFocus;
} | null;

function useConnectorsPageState() {
  const read = useConnectors();
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const offline = useOffline();
  const custom = useCustomMcp();
  const catalog = useMcpCatalog();
  const presets = catalog.data?.presets ?? [];
  const [preset, setPreset] = useState<McpPresetView | null>(null);
  const adding = nav.tab === ADD_ACCOUNT;
  const [linked] = useState(nav.id);
  const [sheet, setSheet] = useState<Sheet>(
    linked ? { id: linked, mode: adding ? "add" : "connect" } : null,
  );
  // The kind of app a link names, or the one last pressed here.
  const [openAt] = useState(() => stopOf(nav.view?.shelf ?? (adding ? null : nav.tab)));
  const [at, setAt] = useState<string | null>(openAt);
  // What the user set out to connect from here, by its app: it keeps its place once it is.
  const [asked, setAsked] = useState<ReadonlySet<string>>(new Set());
  const [pickedCustom, pickCustom] = useState<CustomSheet>(null);
  const [showsLinked, setShowsLinked] = useState(true);
  const setCustomSheet = (next: CustomSheet) => {
    setShowsLinked(false);
    pickCustom(next);
  };
  const [find, setFind] = useState("");
  const again = useAgain(setSheet);
  const pick = (stop: string) => {
    setAt(stop);
    navigator.remember({ ...navigator.$nav.get().view, shelf: stop });
  };
  const local = useLocalConnectors();
  const list = [...(read.data?.connectors ?? []), ...local];
  const shelves = read.data?.shelves ?? [];
  const need = list.filter(needsYou);
  const connected = connectedRows(list).filter((c) => matches(c, shelves, find));
  const customs = custom.data?.connections ?? [];
  const foundCustoms = customs.filter((connection) =>
    matchesMcpConnection({ connection, find, presets }),
  );
  const linkedCustom = showsLinked ? customs.find((c) => c.id === linked) : undefined;
  const customSheet: CustomSheet =
    pickedCustom ??
    (linkedCustom
      ? customLost(linkedCustom)
        ? reconnecting(linkedCustom)
        : { kind: "manage", id: linkedCustom.id }
      : null);
  const rows = list.filter((c) => toAdd(c) || (c.status === "on" && asked.has(connectorId(c))));
  const groups = addGroups({ rows: rows.filter((c) => matches(c, shelves, find)), presets, find });
  const kinds = addGroups({ rows, presets, find: "" });
  const open = (c: Connector) => {
    if (toAdd(c)) setAsked((was) => new Set(was).add(connectorId(c)));
    setSheet({ id: c.id, mode: "connect" });
  };
  const firstMail =
    need.length === 0 && customs.length === 0 && !list.some((c) => c.status === "on" && reads(c))
      ? list.find((c) => c.status === "off" && ["google", "microsoft"].includes(connectorId(c)))
      : undefined;
  useSaid(
    firstMail && !read.isPending && !read.isError
      ? [
          {
            words: "Connect",
            run: () => open(firstMail),
            effect: "goes",
            doing: `Opening ${firstMail.name}`,
          },
        ]
      : [],
  );
  return {
    read,
    offline,
    custom,
    catalog,
    presets,
    preset,
    setPreset,
    sheet,
    setSheet,
    openAt,
    at,
    setAt,
    pick,
    customSheet,
    setCustomSheet,
    find,
    setFind,
    again,
    local,
    list,
    connected,
    customs,
    foundCustoms,
    groups,
    kinds,
    open,
  };
}

export function ConnectorsBody({ head }: { head: HTMLElement | null }) {
  const s = useConnectorsPageState();
  const ways = useWaysInShown();
  const searching = s.find.trim() !== "";
  const linked = s.connected.length + s.foundCustoms.length;
  const files = ways && !searching;
  const found = linked + s.groups.length;
  const stops = [
    ...(waitingIn(s.list, s.customs) > 0
      ? [{ name: WAITING_STOP, count: waitingIn(s.connected, s.foundCustoms) }]
      : []),
    ...(connectedCount(s.list, s.customs) > 0
      ? [{ name: CONNECTED_STOP, count: connectedCount(s.connected, s.foundCustoms) }]
      : []),
    // One that holds only what can't be connected yet has its tab while it is looked for.
    ...CATEGORIES.flatMap(({ name }) => {
      const group = s.groups.find((one) => one.name === name);
      const known = group ?? s.kinds.find((one) => one.name === name);
      return known ? [{ name, count: group?.tiles.length ?? 0 }] : [];
    }),
    ...(ways ? [{ name: WAYS_STOP, ...(files ? {} : { count: 0 }) }] : []),
  ];
  const answered = s.read.data !== undefined;
  const readable = !s.read.isPending && !(s.read.isError && !s.local.length);
  const manage = (c: Connector, focus?: SetupFocus) =>
    s.setSheet({ id: c.id, mode: "manage", ...(focus ? { focus } : {}) });
  return (
    <>
      {!s.read.isError && (
        <ConnectorsLine
          list={s.list}
          custom={s.customs}
          loading={s.read.isPending}
          offline={s.offline}
        />
      )}
      {s.read.isPending && <Skeleton rows={9} height={56} columns={3} />}
      {s.read.isError && (
        <ReadFailed
          what="your connectors"
          busy={s.read.isFetching}
          refresh={answered}
          onRetry={() => void s.read.refetch()}
        />
      )}
      {readable && (
        <LaneHead
          slot={head}
          find={s.find}
          onFind={s.setFind}
          onEnter={toFirstFound}
          searchLabel="Search connectors"
          formAnchor="search"
          menuLabel="Go to"
          stops={stops}
          at={s.at}
          onPick={s.pick}
        />
      )}
      {readable && onTheWeb() && (
        <NeedsTheApp>
          iMessage, Apple Notes, your Mac&apos;s files and Obsidian connect in the Atlas app on your
          computer.
        </NeedsTheApp>
      )}
      {readable && answered && s.custom.isError && (
        <CustomReadFailed onRetry={() => void s.custom.refetch()} />
      )}
      {readable && answered && s.catalog.isError && (
        <p role="alert" className="m-0 flex items-center gap-2 text-meta text-ink-2">
          More apps could not be read.
          <Button variant="ghost" size="sm" onClick={() => void s.catalog.refetch()}>
            Try again
          </Button>
        </p>
      )}
      {readable && searching && found === 0 && (
        <Empty title={`No app called “${s.find.trim()}”.`} />
      )}
      {(files || (readable && (found > 0 || !searching))) && (
        <Lane
          label="Connectors"
          order={[
            ...s.connected.map(cardKey),
            ...s.foundCustoms.map(cardKey),
            ...s.groups.flatMap(({ tiles }) => tiles.map((tile) => tile.key)),
          ].join(" ")}
          find={s.find}
          openAt={s.openAt}
          onStop={s.setAt}
        >
          {readable && linked > 0 && (
            <ConnectedList
              rows={s.connected}
              custom={s.foundCustoms}
              presets={s.presets}
              answered={answered}
              offline={s.offline}
              onManage={manage}
              onManageCustom={(c) => s.setCustomSheet({ kind: "manage", id: c.id })}
              onReconnect={s.open}
              onReconnectCustom={(c) => s.setCustomSheet(reconnecting(c))}
            />
          )}
          {readable && (
            <AddAnApp
              groups={s.groups}
              nothing={
                searching || !answered
                  ? null
                  : s.list.some((c) => !toAdd(c))
                    ? "Everything Atlas can read is connected."
                    : "Atlas lists nothing to connect yet."
              }
              cards={asCards(s.list, s.presets)}
              offline={s.offline}
              onConnect={s.open}
              onManage={(c) => manage(c)}
              onConnectPreset={s.setPreset}
            />
          )}
          {files && <OtherWaysIn />}
        </Lane>
      )}
      {s.preset && (
        <McpSetup
          target={{ kind: "new-preset", preset: s.preset }}
          onClose={() => s.setPreset(null)}
        />
      )}
      <CustomSheets sheet={s.customSheet} onSheet={s.setCustomSheet} />
      <Sheets list={s.list} sheet={s.sheet} onSheet={s.setSheet} onAgain={s.again} />
    </>
  );
}

const waitingIn = (list: readonly Connector[], customs: readonly McpConnectionView[]) =>
  lostIds(list, customs).length + setupIds(list, customs).length;

function ConnectorsLine({
  list,
  custom,
  loading,
  offline,
}: {
  list: readonly Connector[];
  custom: readonly McpConnectionView[];
  loading: boolean;
  offline: boolean;
}) {
  if (loading) return <AtlasLine text="Reading what Atlas is connected to." />;
  if (list.length === 0 && custom.length === 0) {
    return <AtlasLine text="Atlas lists nothing to connect yet." />;
  }
  if (offline) {
    const count = connectedCount(list, custom);
    const need = lostIds(list, custom).length;
    const counts = count > 0 ? countsLine(count, need) : "Nothing is connected yet.";
    return (
      <AtlasLine
        text={`${counts} Atlas hasn't answered yet: what it reads catches up once it's back.`}
      />
    );
  }
  return null;
}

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
  const [held, hold] = useState<Sheet>(null);
  const c =
    sheet &&
    (list.find((one) => one.id === sheet.id) ??
      list.find((one) => one.identity?.connector === sheet.id));
  if (!sheet || !c) return null;
  const close = () => onSheet(null);
  if (c.local) return <LocalManage c={c} local={c.local} onClose={close} />;
  if (sheet.mode === "disconnect") {
    return (
      <DisconnectSheet
        c={c}
        onKeep={() => onSheet({ id: c.id, mode: "manage" })}
        onGone={close}
        onAgain={() => onAgain(connectorId(c))}
      />
    );
  }
  if (sheet.mode === "manage" || (c.status === "on" && held !== sheet)) {
    return (
      <ManageSheet
        c={c}
        adding={sheet.mode === "add"}
        {...(sheet.focus ? { focus: sheet.focus } : {})}
        onDisconnect={() => onSheet({ id: c.id, mode: "disconnect" })}
        onClose={close}
      />
    );
  }
  return <ConsentSheet c={c} onDone={close} onClose={close} onStepLeft={() => hold(sheet)} />;
}
