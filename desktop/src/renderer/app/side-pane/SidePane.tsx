// The side pane beside a session's chat: one item at a time, with a switcher, Expand and Close.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { type CSSProperties, use, useEffect, useRef, useState } from "react";
import type { ChatMode, TeammateView } from "../../../contract/generated";
import { useFile } from "../../api/files";
import { useEngine } from "../../api/engine-context";
import { useFilesApi } from "../../api/published-files";
import { useSessionFiles } from "../../api/session-files";
import { Icon, type IconName } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { cn } from "../../lib/utils";
import { showInFolderWord } from "../../lib/platform";
import type { Reply } from "../../store/chat";
import { ScreenContext, type ScreenState, useScreenStore } from "../../store/screen";
import {
  CHAT_FILES_ITEM,
  codeWorkspaceItem,
  type PaneFile,
  type PaneItem,
  SCREEN_ITEM,
  TEAMMATE_DETAILS_ITEM,
  sameItem,
  useSidePane,
} from "../../store/side-pane";
import { ViewPane } from "../views/ViewPane";
import { viewLabel } from "../views/view-words";
import { CodingJobView } from "../cards/CodingJobView";
import { downloadFile, downloadWords } from "../files/download";
import { DriveFileKey } from "../files/DriveFileKey";
import { macPathOf } from "../../api/mac-file-sources";
import { sentFileOf } from "../../api/sent-file-sources";
import { cardFileOf } from "../../api/card-file-sources";
import { FileBody } from "../files/FileView";
import { isCanvas } from "../files/download";
import { PaneTools } from "./pane-tools";
import { isWebPage } from "../files/SealedPage";
import { SharePanel } from "../files/SharePanel";
import { $sharingNext } from "../../store/sharing";
import { PaneDivider } from "./PaneDivider";
import {
  BrowserStatusDot,
  BrowserStatusPill,
  browserStatus,
  cloudComputerUse,
  pictureOf,
  placeWords,
  ScreenBody,
  ScreenTeaching,
  waitsForRep,
} from "../screen";
import { ChatFilesView } from "./ChatFilesView";
import { TeammateDetailsView } from "./TeammateDetailsView";
import { useChatStores } from "../session/chat-context";
import { CodeWorkspacePane } from "../session/CodeWorkspacePane";
import { useTasks } from "../session/use-tasks";
import { useChromeCantStart } from "../../api/local-connectors";

const paneWidth = (px: number): CSSProperties & { "--pane-width": string } => ({
  "--pane-width": `${px}px`,
});

export function SidePane({
  sessionId,
  light = null,
  browsingNow = false,
  chatMode,
  teammate = null,
}: {
  sessionId: string | null;
  light?: "rest" | "working" | null;
  browsingNow?: boolean;
  chatMode?: ChatMode | undefined;
  teammate?: TeammateView | null | undefined;
}) {
  const pane = useSidePane();
  const state = useStore(pane.$pane);
  const width = useStore(pane.$width);
  const aside = useRef<HTMLElement>(null);
  const [tools, setTools] = useState<HTMLElement | null>(null);
  const here = pane.of(state, sessionId);
  const nameOf = useItemName();
  const showing = here.showing;
  if (!showing) return null;
  const isDirect = chatMode === "direct";
  const isTeammate = teammate !== null;
  const onScreen = showing.kind === "screen";
  const onView = showing.kind === "view";
  const onChatFiles = showing.kind === "chat_files";
  const onTeammateDetails = showing.kind === "teammate_details";
  const onCodeWorkspace = showing.kind === "code_workspace";
  const hasTabs = (isDirect || isTeammate) && !onCodeWorkspace;
  const editorialSurface = hasTabs || onCodeWorkspace;
  const backKey = (
    <Button
      variant="ghost"
      size="icon-sm"
      className="flex-none min-[901px]:hidden"
      aria-label="Back to chat"
      title="Back to chat"
      onClick={() => pane.close(sessionId)}
    >
      <Icon name="left" size="s" />
    </Button>
  );
  const windowKeys = (
    <>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={here.expanded ? "Show the chat" : "Expand"}
        title={here.expanded ? "Show the chat" : "Expand"}
        onClick={() => pane.toggleExpanded(sessionId)}
      >
        <Icon name={here.expanded ? "collapse" : "expand"} size="s" />
      </Button>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label="Close"
        title="Close"
        onClick={() => pane.close(sessionId)}
      >
        <Icon name="x" size="s" />
      </Button>
    </>
  );
  return (
    <aside
      ref={aside}
      aria-label={
        showing.kind === "view"
          ? viewLabel(showing.name)
          : showing.kind === "screen"
            ? nameOf(showing)
            : PANE_LABEL[showing.kind]
      }
      data-pane=""
      tabIndex={-1}
      style={width && !here.expanded ? paneWidth(width) : undefined}
      className={cn(
        "flex min-h-0 min-w-0 flex-col border-l border-hair outline-none",
        editorialSurface ? "bg-paper" : "bg-paper-2",
        here.expanded
          ? "relative w-full flex-1 border-b border-l-0 border-hair"
          : "relative w-[var(--pane-width,50%)] min-w-[360px] flex-none",
        !onScreen && light && "dotlight",
        !onScreen && light === "working" && "dotlight-working",
        "max-[900px]:w-full max-[900px]:min-w-0 max-[900px]:border-l-0",
      )}
    >
      {!here.expanded && <PaneDivider pane={aside} />}
      {onCodeWorkspace ? (
        <CodeWorkspacePane
          sessionId={showing.sessionId}
          initialTab={showing.tab}
          onTabChange={(nextTab) =>
            pane.open(sessionId, codeWorkspaceItem(showing.sessionId, nextTab))
          }
          headerStart={backKey}
          headerEnd={windowKeys}
        />
      ) : (
        <>
          <header
            className={cn(
              "flex flex-none items-center gap-1.5 border-b",
              hasTabs
                ? "h-12 border-hair-2 bg-paper py-0 pr-2.5 pl-3"
                : cn(
                    "border-hair-2 bg-paper-2 pr-2.5 pl-3",
                    onScreen && here.expanded ? "py-1.5" : "py-2.5",
                  ),
            )}
          >
            {backKey}
            {hasTabs ? (
              <SegmentedPaneTabs
                sessionId={sessionId}
                showing={showing}
                opened={here.opened}
                browsingNow={browsingNow}
                showDetails={isTeammate}
                nameOf={nameOf}
              />
            ) : (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    type="button"
                    aria-label={`Showing ${nameOf(showing)}`}
                    variant="picker"
                    className="min-w-0"
                  >
                    <Icon name={PANE_ICON[showing.kind]} size="s" />
                    <span className="truncate">{nameOf(showing)}</span>
                    <Icon name="down" size="xs" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start" className="w-[min(300px,80vw)]">
                  {here.opened.map((item) => (
                    <DropdownMenuItem key={item.id} onSelect={() => pane.open(sessionId, item)}>
                      <Icon name={PANE_ICON[item.kind]} size="s" />
                      <span className="min-w-0 flex-1 truncate">{nameOf(item)}</span>
                      {sameItem(showing, item) && <Icon name="check" size="xs" />}
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
            {onScreen && !hasTabs && <ScreenHeaderStatus browsingNow={browsingNow} />}
            <div className="ml-auto flex flex-none items-center gap-1">
              <div ref={setTools} className="flex items-center empty:hidden" />
              {onScreen && !hasTabs ? (
                <ScreenKeys />
              ) : (
                showing.kind === "file" && <FileKeys file={showing} />
              )}
              {!onView && !onChatFiles && !onTeammateDetails && !(onScreen && hasTabs) && (
                <span aria-hidden="true" className="mx-0.5 h-5 w-px bg-hair" />
              )}
              {windowKeys}
            </div>
          </header>
          {showing.kind === "screen" ? (
            <OnScreen expanded={here.expanded} browsingNow={browsingNow} framed={hasTabs} />
          ) : onView ? (
            <ViewPane sessionId={sessionId} item={showing} />
          ) : showing.kind === "coding_job" ? (
            <CodingJobView jobId={showing.jobId} />
          ) : onChatFiles ? (
            <ChatFilesView sessionId={sessionId} />
          ) : onTeammateDetails && teammate ? (
            <TeammateDetailsView teammate={teammate} />
          ) : showing.kind === "file" ? (
            <PaneTools value={tools}>
              {hasTabs && (
                <div
                  data-file-back-bar=""
                  className="flex flex-none items-center gap-2 border-b border-hair bg-paper px-4 py-2"
                >
                  <button
                    type="button"
                    data-raw="chip"
                    onClick={() => pane.open(sessionId, CHAT_FILES_ITEM)}
                    className="inline-flex flex-none items-center gap-1 rounded-[6px] px-1.5 py-0.5 text-faint font-medium text-ink-2 transition-colors outline-none hover:bg-paper-2 hover:text-ink focus-visible:ring-2 focus-visible:ring-grow-line"
                  >
                    <Icon name="left" size="xs" />
                    <span>All files</span>
                  </button>
                  <span className="min-w-0 flex-1 truncate text-faint text-ink-3">
                    {showing.name}
                  </span>
                </div>
              )}
              <FilePreview id={showing.id} />
            </PaneTools>
          ) : null}
        </>
      )}
    </aside>
  );
}

const PANE_LABEL: Record<Exclude<PaneItem["kind"], "view" | "screen">, string> = {
  file: "Preview",
  coding_job: "Coding job",
  code_workspace: "Code workspace",
  chat_files: "Files",
  teammate_details: "Details",
};
const PANE_ICON: Record<PaneItem["kind"], IconName> = {
  file: "doc",
  screen: "computer",
  coding_job: "eng",
  code_workspace: "eng",
  view: "plug",
  chat_files: "folder",
  teammate_details: "people",
};

function SegmentedPaneTabs({
  sessionId,
  showing,
  opened,
  browsingNow: sessionBrowsing,
  showDetails,
  nameOf,
}: {
  sessionId: string | null;
  showing: PaneItem;
  opened: readonly PaneItem[];
  browsingNow: boolean;
  showDetails: boolean;
  nameOf: (item: PaneItem) => string;
}) {
  const pane = useSidePane();
  const screen = use(ScreenContext);
  const screenState = useStore(screen?.$screen ?? NO_SCREEN_STATUS);
  const liveBrowsingNow = useBrowsingNow(screenState.sessionId, sessionBrowsing);
  const status = browserStatus(screenState, liveBrowsingNow);
  const sessionFiles = (useSessionFiles(sessionId).data ?? []).filter((file) => !file.plan);
  const showBrowser =
    showDetails ||
    (screenState.browser !== null && screenState.browser !== "none") ||
    showing.kind === "screen";
  const browserDot = liveBrowsingNow
    ? ("browsing" as const)
    : status && status.kind !== "sleeping"
      ? status.kind
      : null;

  const extraItems: PaneItem[] = opened.filter(
    (item) => item.kind === "view" || item.kind === "coding_job" || item.kind === "code_workspace",
  );
  if (
    (showing.kind === "view" || showing.kind === "coding_job") &&
    !extraItems.some((item) => sameItem(item, showing))
  ) {
    extraItems.push(showing);
  }

  const detailsActive = showing.kind === "teammate_details";
  const filesActive = showing.kind === "chat_files" || showing.kind === "file";
  const browserActive = showing.kind === "screen";
  const tabClass = (active: boolean) =>
    cn(
      "inline-flex min-w-0 items-center gap-1.5 rounded-[6px] px-2.5 py-1 text-faint font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-grow-line",
      active ? "bg-paper-2 text-ink shadow-(--shadow-sheet)" : "text-ink-3 hover:text-ink",
    );

  return (
    <div
      role="tablist"
      data-pane-tabs="segmented"
      aria-label={showDetails ? "Teammate panel" : "Chat panel"}
      className="inline-flex min-w-0 items-center gap-0.5 rounded-[10px] border border-hair-2 bg-paper-3 p-0.5"
    >
      {showDetails && (
        <button
          type="button"
          role="tab"
          data-raw="chip"
          aria-selected={detailsActive}
          onClick={() => pane.open(sessionId, TEAMMATE_DETAILS_ITEM)}
          className={tabClass(detailsActive)}
        >
          <Icon name="people" size="xs" className="flex-none" />
          <span>Details</span>
        </button>
      )}
      <button
        type="button"
        role="tab"
        data-raw="chip"
        aria-selected={filesActive}
        onClick={() => pane.open(sessionId, CHAT_FILES_ITEM)}
        className={tabClass(filesActive)}
      >
        <Icon name="folder" size="xs" className="flex-none" />
        <span>Files</span>
        {sessionFiles.length > 0 && (
          <span
            data-tab-count=""
            className="rounded-full bg-paper-3 px-1.5 py-0.5 text-[10px] leading-none font-medium text-ink-2 tabular-nums"
          >
            {sessionFiles.length}
          </span>
        )}
      </button>
      {showBrowser && (
        <button
          type="button"
          role="tab"
          data-raw="chip"
          aria-selected={browserActive}
          onClick={() => pane.open(sessionId, SCREEN_ITEM)}
          className={tabClass(browserActive)}
        >
          <Icon name="globe" size="xs" className="flex-none" />
          <span>Browser</span>
          {browserDot && <BrowserStatusDot kind={browserDot} />}
        </button>
      )}
      {extraItems.map((item) => {
        const active = sameItem(showing, item);
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            data-raw="chip"
            aria-selected={active}
            onClick={() => pane.open(sessionId, item)}
            className={tabClass(active)}
          >
            <span className="max-w-[120px] truncate">{nameOf(item)}</span>
          </button>
        );
      })}
    </div>
  );
}

function FilePreview({ id }: { id: string }) {
  const file = useFile(id);
  const sharing = useStore($sharingNext) === id;
  useEffect(
    () => () => {
      if ($sharingNext.get() === id) $sharingNext.set(null);
    },
    [id],
  );
  const pages = file.data?.kind === "pdf" || file.data?.kind === "office";
  const fills =
    !!file.data && (isCanvas(file.data) || (file.data.meta.retained && isWebPage(file.data)));
  return (
    <div
      className={cn(
        "flex min-h-0 flex-1 flex-col overflow-auto bg-well",
        pages &&
          "[&_.file-preview-stage]:h-auto [&_.file-preview-stage]:min-h-0 [&_.file-preview-stage]:flex-1",
        fills &&
          "bg-paper-2 [&_iframe]:min-h-0 [&_iframe]:rounded-none [&_iframe]:shadow-none [&>p]:m-sheet",
        !pages && !fills && "gap-3.5 p-sheet",
      )}
    >
      {sharing && file.data && <SharePanel file={file.data} />}
      {file.isError || file.data === null ? (
        <p className="m-0 text-meta text-ink-2">Atlas can&apos;t open this file right now.</p>
      ) : file.data ? (
        <FileBody file={file.data} zoom={false} />
      ) : (
        <Skeleton />
      )}
    </div>
  );
}

function FileKeys({ file }: { file: PaneFile }) {
  const path = macPathOf(file.id);
  if (path !== null) return <MacFileKeys path={path} name={file.name} />;
  return sentFileOf(file.id) || cardFileOf(file.id) ? (
    <SentFileKeys file={file} />
  ) : (
    <MadeFileKeys file={file} />
  );
}

function SentFileKeys({ file }: { file: PaneFile }) {
  const files = useFilesApi();
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    await downloadFile(files, file);
    setBusy(false);
  };
  return (
    <Button size="sm" disabled={busy} onClick={() => void download()}>
      <Icon name="download" size="xs" />
      Download
    </Button>
  );
}

function MacFileKeys({ path, name }: { path: string; name: string }) {
  const mac = useFilesApi().macFiles;
  const open = async (how: "app" | "finder") => {
    if (!(await window.atlas.mac.openFile(path, how))) toast(`Atlas couldn't open ${name}.`);
  };
  const download = async () => {
    const file = await mac.read(path);
    if (!file || !(await window.atlas.files.saveToDownloads(file.name, file.data)))
      toast(`Atlas couldn't download ${name}.`);
  };
  if (!mac.here)
    return (
      <Button size="sm" onClick={() => void download()}>
        <Icon name="download" size="xs" />
        Download
      </Button>
    );
  return (
    <>
      <Button size="sm" onClick={() => void open("app")}>
        Open
      </Button>
      <Button size="sm" variant="ghost" onClick={() => void open("finder")}>
        {showInFolderWord()}
      </Button>
    </>
  );
}

function MadeFileKeys({ file }: { file: PaneFile }) {
  const files = useFilesApi();
  const opened = useFile(file.id).data;
  const [busy, setBusy] = useState(false);
  const downloading = downloadWords(opened ?? file);
  const download = async () => {
    setBusy(true);
    await downloadFile(files, opened ?? file);
    setBusy(false);
  };
  return (
    <>
      {downloading && (
        <Button size="sm" disabled={busy} onClick={() => void download()}>
          <Icon name="download" size="xs" />
          {downloading}
        </Button>
      )}
      {opened?.drive && (
        <DriveFileKey driveFile={opened.drive.file} removed={opened.drive.removed} />
      )}
    </>
  );
}

function useNewestReply(): Reply | null {
  const messages = useStore(useChatStores().chat.$chat).messages;
  const last = messages.at(-1);
  return last?.role === "atlas" ? last : null;
}

function ScreenHeaderStatus({ browsingNow: sessionBrowsing }: { browsingNow: boolean }) {
  const screen = use(ScreenContext);
  const state = useStore(screen?.$screen ?? NO_SCREEN_STATUS);
  const browsingNow = useBrowsingNow(state.sessionId, sessionBrowsing);
  const status = browserStatus(state, browsingNow);
  return status ? <BrowserStatusPill status={status} /> : null;
}

const NO_SCREEN = atom<Pick<ScreenState, "browser">>({ browser: null });
const NO_SCREEN_STATUS = atom<
  Pick<ScreenState, "sessionId" | "browser" | "holder" | "chromeStatus" | "opening" | "showing">
>({
  sessionId: null,
  browser: null,
  holder: "atlas",
  chromeStatus: null,
  opening: false,
  showing: false,
});

function useItemName(): (item: PaneItem) => string {
  const screen = use(ScreenContext);
  const browser = useStore(screen?.$screen ?? NO_SCREEN).browser;
  return (item) =>
    item.kind === "screen"
      ? placeWords(browser).name
      : item.kind === "chat_files"
        ? "Files"
        : item.kind === "teammate_details"
          ? "Details"
          : item.name;
}

function ScreenKeys() {
  const engine = useEngine();
  const screen = useScreenStore();
  const state = useStore(screen.$screen);
  const holder = state.holder;
  const asked = waitsForRep(state, useNewestReply());
  const words = placeWords(state.browser);
  return (
    <>
      {holder === "user" ? (
        <Button
          variant="yes"
          size="sm"
          disabled={state.pending !== null}
          aria-busy={state.pending === "handBack" || undefined}
          onClick={() => void screen.handBack()}
        >
          <Icon name="hand" size="xs" />
          Hand back
        </Button>
      ) : (
        <Button
          variant="yes"
          size="sm"
          disabled={state.opening || state.pending !== null}
          aria-busy={state.pending === "takeOver" || undefined}
          onClick={() => void screen.takeOver(asked)}
        >
          <Icon name="hand" size="xs" />
          {words.takeOver}
        </Button>
      )}
      <ScreenTeaching engine={engine} screen={screen} />
    </>
  );
}

function useBrowsingNow(sessionId: string | null, sessionBrowsing: boolean): boolean {
  const {
    messages,
    sessionId: openSessionId,
    onCloudComputer,
  } = useStore(useChatStores().chat.$chat);
  const tasks = useTasks({ sessionId }).data?.tasks ?? [];
  const active =
    messages.some((message) => message.role === "atlas" && message.status === "streaming") ||
    tasks.some(
      (task) => !task.parent_id && task.status === "waiting" && task.wait_reason === "children",
    );
  const cantStart = useChromeCantStart();
  return (
    (sessionBrowsing ||
      cloudComputerUse(messages, tasks, openSessionId === sessionId && active && onCloudComputer)
        .now) &&
    !cantStart
  );
}

function OnScreen({
  expanded,
  browsingNow: sessionBrowsing,
  framed = false,
}: {
  expanded: boolean;
  browsingNow: boolean;
  framed?: boolean;
}) {
  const engine = useEngine();
  const screen = useScreenStore();
  const state = useStore(screen.$screen);
  const asked = waitsForRep(state, useNewestReply());
  const browsingNow = useBrowsingNow(state.sessionId, sessionBrowsing);
  const body = (
    <>
      {pictureOf(state) !== "page" && (state.pageTitle || state.pageUrl) && (
        <div className="flex min-w-0 flex-none items-center gap-2 border-b border-hair-2 bg-paper-2 px-3 py-2">
          <div className="flex min-w-0 flex-1 items-center gap-1.5 rounded-full border border-hair-2 bg-paper px-3 py-1 text-faint text-ink-2">
            <Icon name="globe" size="xs" className="flex-none text-ink-3" />
            {state.pageTitle && (
              <span className="truncate font-medium text-ink">{state.pageTitle}</span>
            )}
            {state.pageTitle && state.pageUrl && (
              <span aria-hidden="true" className="flex-none text-ink-3">
                ·
              </span>
            )}
            {state.pageUrl && <span className="min-w-0 truncate text-ink-3">{state.pageUrl}</span>}
          </div>
        </div>
      )}
      <ScreenBody
        engine={engine}
        screen={screen}
        expanded={expanded}
        asked={asked}
        browsingNow={browsingNow}
      />
    </>
  );
  if (!framed) return body;
  return (
    <div className="flex min-h-0 flex-1 flex-col bg-paper p-3">
      <div
        data-bento-browser-frame=""
        className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-[14px] border border-hair bg-paper-2 shadow-(--shadow-sheet)"
      >
        <div className="flex flex-none flex-wrap items-center justify-between gap-2 border-b border-hair-2 bg-paper-2 px-3 py-2">
          <div className="flex min-w-0 items-center gap-2">
            <ScreenHeaderStatus browsingNow={sessionBrowsing} />
          </div>
          <div className="flex flex-none items-center gap-1.5">
            <ScreenKeys />
          </div>
        </div>
        {body}
      </div>
    </div>
  );
}
