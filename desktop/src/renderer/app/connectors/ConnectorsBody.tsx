// Shared Connectors body used by ConnectorsPage and Plugins > Connectors (no shell/home imports).
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useRef, useState } from "react";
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
import { AtlasLine, ReadFailed, Skeleton, type Stat } from "../../components/page";
import { useSaid } from "../../components/say";
import { onTheWeb } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { AddAnApp, type SectionPick, sectionOf } from "./AddAnApp";
import { cardKey, ConnectedList, labelOf, showConnectedCard } from "./ConnectedList";
import { ConsentSheet } from "./ConsentSheet";
import {
  connectedCount,
  connectedRows,
  countsLine,
  lostIds,
  matches,
  reads,
  type SetupFocus,
  setupIds,
  toAdd,
} from "./connector-words";
import { CustomReadFailed, type CustomSheet, CustomSheets, reconnecting } from "./CustomMcp";
import { LocalManage } from "./LocalManage";
import { LostBanners } from "./LostBanners";
import { DisconnectSheet, ManageSheet } from "./ManageSheet";
import { McpSetup } from "./McpSetup";

type Sheet = {
  id: string;
  mode: "connect" | "manage" | "disconnect" | "add";
  focus?: SetupFocus;
} | null;

export function useConnectorsPageState() {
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
  const [picked, setPicked] = useState<SectionPick>(() =>
    sectionOf(nav.view?.shelf ?? (adding ? null : nav.tab)),
  );
  const [pickedCustom, pickCustom] = useState<CustomSheet>(null);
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
  const needCount = lostIds(list, customs).length;
  const setupCount = setupIds(list, customs).length;
  const headerStats: Stat[] =
    !read.isPending && !read.isError && count > 0
      ? [
          ["plug", count, "connected"],
          ...(needCount > 0 ? [["alert", needCount, "needs you"] as Stat] : []),
          ...(setupCount > 0 ? [["info", setupCount, "needs setup"] as Stat] : []),
        ]
      : [];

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
    picked,
    pick,
    customSheet,
    setCustomSheet,
    find,
    setFind,
    again,
    local,
    list,
    need,
    connected,
    customs,
    lostCustom,
    count,
    addRows,
    foundConnected,
    open,
    headerStats,
  };
}

export function ConnectorsBody({
  after,
  showLine = false,
}: {
  after?: ReactNode;
  showLine?: boolean;
}) {
  const state = useConnectorsPageState();
  return <ConnectorsContent state={state} after={after} showLine={showLine} />;
}

export function ConnectorsContent({
  state: s,
  after,
  showLine = false,
}: {
  state: ReturnType<typeof useConnectorsPageState>;
  after?: ReactNode;
  showLine?: boolean;
}) {
  return (
    <div className="flex flex-col gap-8">
      {showLine && (!s.read.isError || s.local.length > 0) && (
        <ConnectorsLine
          list={s.list}
          custom={s.customs}
          loading={s.read.isPending}
          failed={s.read.isError}
          offline={s.offline}
          onRetry={() => void s.read.refetch()}
        />
      )}
      {s.read.isPending ? (
        <Skeleton rows={9} height={56} columns={3} />
      ) : s.read.isError && !s.local.length ? (
        <ReadFailed
          what="your connectors"
          busy={s.read.isFetching}
          onRetry={() => void s.read.refetch()}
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
            lost={s.need}
            custom={s.lostCustom}
            offline={s.offline}
            onReconnect={s.open}
            onReconnectCustom={(c) => s.setCustomSheet(reconnecting(c))}
          />
          {s.count > 0 && (
            <section
              aria-label="Connected"
              data-ui-anchor="connected"
              className="@container flex flex-col gap-2.5"
            >
              <h2 className="m-0 text-row font-medium">
                Connected <span className="font-normal text-ink-3 tabular-nums">{s.count}</span>
              </h2>
              <ConnectedList
                rows={s.connected}
                custom={s.customs}
                presets={s.presets}
                offline={s.offline}
                onManage={(c, focus) =>
                  s.setSheet({ id: c.id, mode: "manage", ...(focus ? { focus } : {}) })
                }
                onManageCustom={(c) => s.setCustomSheet({ kind: "manage", id: c.id })}
              />
            </section>
          )}
          {s.custom.isError && <CustomReadFailed onRetry={() => void s.custom.refetch()} />}
          <AddAnApp
            list={s.list}
            rows={s.addRows}
            find={s.find}
            onFind={s.setFind}
            offline={s.offline}
            presets={s.presets}
            catalogFailed={s.catalog.isError}
            onRetryCatalog={() => void s.catalog.refetch()}
            onConnectPreset={s.setPreset}
            picked={s.picked}
            onPick={s.pick}
            onConnect={s.open}
            connected={s.foundConnected}
            onShowConnected={showConnectedCard}
          />
        </>
      )}
      {after}
      {s.preset && (
        <McpSetup
          target={{ kind: "new-preset", preset: s.preset }}
          onClose={() => s.setPreset(null)}
        />
      )}
      <CustomSheets sheet={s.customSheet} onSheet={s.setCustomSheet} />
      <Sheets list={s.list} sheet={s.sheet} onSheet={s.setSheet} onAgain={s.again} />
    </div>
  );
}

export function ConnectorsLine({
  list,
  custom,
  loading,
  failed,
  offline,
  onRetry,
}: {
  list: readonly Connector[];
  custom: readonly McpConnectionView[];
  loading: boolean;
  failed: boolean;
  offline: boolean;
  onRetry: () => void;
}) {
  if (failed) {
    return (
      <AtlasLine
        text="Atlas can't reach your connectors right now, so it can't say what is connected."
        acts={[{ label: "Try again", run: onRetry }]}
      />
    );
  }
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
