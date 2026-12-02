// The side pane beside a session's chat (Hermes's preview pane; Claude's artifact panel): one item
// at a time, a switcher of what the rep opened in this session, Expand (the pane takes the page)
// and Close. A file shows its preview with Download and Save to Drive, a Drive file Open in {app}
// instead (DriveFileKey.tsx); the Screen shows the cloud computer fitted to the pane, Take over or
// Hand back, and Teach a task; a coding job shows its own work as it goes (CodingJobView.tsx).
import { useStore } from "@nanostores/react";
import { type CSSProperties, useEffect, useRef, useState } from "react";
import { useFile } from "../../api/files";
import { useEngine } from "../../api/engine-context";
import { useSources } from "../../api/sources";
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
import type { Reply } from "../../store/chat";
import { useScreenStore } from "../../store/screen";
import { type PaneFile, type PaneItem, sameItem, useSidePane } from "../../store/side-pane";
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
import { placeWords, ScreenBody, ScreenTeaching, waitsForRep } from "../screen";
import { useChatStores } from "../session/chat-context";

/** The pane's width, for the layout to read as a CSS variable. */
const paneWidth = (px: number): CSSProperties & { "--pane-width": string } => ({
  "--pane-width": `${px}px`,
});

export function SidePane({
  sessionId,
  light = null,
}: {
  sessionId: string | null;
  /** The pane's light: "rest" in Full with nothing waiting (S30), "working" while Atlas works on
   * the view or Canvas it shows with nothing lit (S31). */
  light?: "rest" | "working" | null;
}) {
  const pane = useSidePane();
  const state = useStore(pane.$pane);
  const width = useStore(pane.$width);
  const aside = useRef<HTMLElement>(null);
  const [tools, setTools] = useState<HTMLElement | null>(null);
  const here = pane.of(state, sessionId);
  const showing = here.showing;
  if (!showing) return null;
  const onScreen = showing.kind === "screen";
  const onView = showing.kind === "view";
  return (
    <aside
      ref={aside}
      aria-label={showing.kind === "view" ? viewLabel(showing.name) : PANE_LABEL[showing.kind]}
      data-pane=""
      tabIndex={-1}
      style={width && !here.expanded ? paneWidth(width) : undefined}
      className={cn(
        "flex min-h-0 min-w-0 flex-col border-l border-hair bg-paper-2 outline-none",
        // Full: the pane takes the page above the box, which stays (S30).
        here.expanded
          ? "relative w-full flex-1 border-l-0"
          : "relative w-[var(--pane-width,50%)] min-w-[360px] flex-none",
        light && "dotlight",
        light === "working" && "dotlight-working",
        // A small window: the pane takes the page and the chat waits behind Back to chat.
        "max-[900px]:w-full max-[900px]:min-w-0 max-[900px]:border-l-0",
      )}
    >
      {!here.expanded && <PaneDivider pane={aside} />}
      <header className="flex flex-none items-center gap-1.5 border-b border-hair-2 py-2.5 pr-2.5 pl-3">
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
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              aria-label={`Showing ${showing.name}`}
              variant="picker"
              className="min-w-0"
            >
              <Icon name={PANE_ICON[showing.kind]} size="s" />
              <span className="truncate">{showing.name}</span>
              <Icon name="down" size="xs" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-[min(300px,80vw)]">
            {here.opened.map((item) => (
              <DropdownMenuItem key={item.id} onSelect={() => pane.open(sessionId, item)}>
                <Icon name={PANE_ICON[item.kind]} size="s" />
                <span className="min-w-0 flex-1 truncate">{item.name}</span>
                {sameItem(showing, item) && <Icon name="check" size="xs" />}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
        <div className="ml-auto flex flex-none items-center gap-1">
          <div ref={setTools} className="flex items-center empty:hidden" />
          {/* A view beside shows only Expand and Close: nothing of it is Atlas's to download. */}
          {onScreen ? <ScreenKeys /> : showing.kind === "file" && <FileKeys file={showing} />}
          {!onView && <span aria-hidden="true" className="mx-0.5 h-5 w-px bg-hair" />}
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
        </div>
      </header>
      {showing.kind === "screen" ? (
        <OnScreen expanded={here.expanded} />
      ) : onView ? (
        <ViewPane sessionId={sessionId} item={showing} />
      ) : showing.kind === "coding_job" ? (
        <CodingJobView jobId={showing.jobId} />
      ) : (
        <PaneTools value={tools}>
          <FilePreview id={showing.id} />
        </PaneTools>
      )}
    </aside>
  );
}

/** What the pane is called, and its icon, by what it shows; a view is called by its app. */
const PANE_LABEL: Record<Exclude<PaneItem["kind"], "view">, string> = {
  file: "Preview",
  screen: "Screen",
  coding_job: "Coding job",
};
const PANE_ICON: Record<PaneItem["kind"], IconName> = {
  file: "doc",
  screen: "computer",
  coding_job: "eng",
  view: "plug",
};

function FilePreview({ id }: { id: string }) {
  const file = useFile(id);
  const sharing = useStore($sharingNext) === id;
  // Asked once: closed and opened again, the file shows alone.
  useEffect(
    () => () => {
      if ($sharingNext.get() === id) $sharingNext.set(null);
    },
    [id],
  );
  const pages = file.data?.kind === "pdf" || file.data?.kind === "office";
  const fills =
    !!file.data && (isCanvas(file.data) || (file.data.retained && isWebPage(file.data)));
  return (
    // Pages fill the pane and scroll themselves; a web page or a Canvas fills it edge to edge, its
    // own page (the user, 2026-11-06: the grey around it was wasted room); anything else scrolls
    // in a padded well.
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
      {sharing && file.data && <SharePanel fileId={file.data.id} name={file.data.name} />}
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

/** A file the rep sent, or one a card sends: theirs already, so only Download (it isn't Atlas's
 * to save to Drive), of the file itself, never the picture the engine draws of a HEIC or TIFF. */
function SentFileKeys({ file }: { file: PaneFile }) {
  const sources = useSources();
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    await downloadFile(sources, file);
    setBusy(false);
  };
  return (
    <Button size="sm" disabled={busy} onClick={() => void download()}>
      <Icon name="download" size="xs" />
      Download
    </Button>
  );
}

/** A file on the rep's Mac stays on it: Open in its own app, or Show in Finder; at the website,
 * which has no Mac of its own, Download, read from the Mac that has it. */
function MacFileKeys({ path, name }: { path: string; name: string }) {
  const mac = useSources().macFiles;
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
        Show in Finder
      </Button>
    </>
  );
}

/** A file Atlas made: Download, which puts it in the user's Downloads, or a Drive file's own key.
 * Share and Save to Drive stay on the Documents page; the pane keeps to reading and downloading
 * (developer, 2026-11-04). */
function MadeFileKeys({ file }: { file: PaneFile }) {
  const sources = useSources();
  const opened = useFile(file.id).data;
  const [busy, setBusy] = useState(false);
  const downloading = downloadWords(opened ?? file);
  const download = async () => {
    setBusy(true);
    await downloadFile(sources, opened ?? file);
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
      {opened?.driveFile && (
        <DriveFileKey driveFile={opened.driveFile} removed={opened.driveRemoved} />
      )}
    </>
  );
}

/** The newest reply in the open session: the one the Screen's state and steps belong to. */
function useNewestReply(): Reply | null {
  const messages = useStore(useChatStores().chat.$chat).messages;
  const last = messages.at(-1);
  return last?.role === "atlas" ? last : null;
}

function ScreenKeys() {
  const engine = useEngine();
  const screen = useScreenStore();
  const state = useStore(screen.$screen);
  const holder = state.holder;
  // Taking over because Atlas asked (a sign-in, a code) makes Hand back carry its task on.
  const asked = waitsForRep(state, useNewestReply());
  return (
    <>
      {holder === "user" ? (
        <Button variant="yes" size="sm" onClick={() => void screen.handBack()}>
          <Icon name="hand" size="xs" />
          Hand back
        </Button>
      ) : (
        <Button variant="yes" size="sm" onClick={() => void screen.takeOver(asked)}>
          <Icon name="hand" size="xs" />
          {placeWords(state.browser).takeOver}
        </Button>
      )}
      <ScreenTeaching engine={engine} screen={screen} />
    </>
  );
}

function OnScreen({ expanded }: { expanded: boolean }) {
  const engine = useEngine();
  const screen = useScreenStore();
  const state = useStore(screen.$screen);
  return (
    <>
      {(state.pageTitle || state.pageUrl) && (
        <p className="m-0 flex min-w-0 flex-none gap-2 border-b border-hair-2 px-3.5 py-1.5 text-faint text-ink-3">
          {state.pageTitle && <span className="truncate">{state.pageTitle}</span>}
          {state.pageUrl && <span className="truncate">{state.pageUrl}</span>}
        </p>
      )}
      <ScreenBody engine={engine} screen={screen} expanded={expanded} />
    </>
  );
}
