// The Screen: the user's cloud computer live, while Atlas works in it.
import { useStore } from "@nanostores/react";
import {
  type DragEvent,
  type MouseEvent,
  type RefObject,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import type { EngineClient } from "../../api";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { Screen, ScreenState } from "../../store/screen";
import { useTasks } from "../session/use-tasks";
import { TeachingButton } from "../teaching/TeachingPanel";
import { BrowserBar, type GoRefusal, TabStrip } from "./BrowserBar";
import { MAX_FILE_BYTES } from "./page-frames";
import { DownloadsStrip, FileChooserModal } from "./PageFilesBar";
import { useScreenStream } from "./screen-stream";
import type {
  DownloadItem,
  MediaOp,
  NavAction,
  ScreenView,
  ShownDialog,
  ShownFileChooser,
  ShownMedia,
  ShownPage,
  TabItem,
  TabOp,
} from "./screen-view";
import {
  clipWords,
  isCloudComputer,
  type Picture,
  pictureOf,
  type PlaceWords,
  placeWords,
  routeWords,
  screenTrouble,
} from "./screen-words";

function useTeachingStarted(screen: Screen): () => void {
  const sessionId = useStore(screen.$screen).sessionId;
  return () => {
    const current = screen.$screen.get();
    if (current.sessionId === sessionId && current.holder !== "user") {
      screen.$screen.set({ ...current, holder: "user" });
    }
  };
}

export function ScreenTeaching({ engine, screen }: { engine: EngineClient; screen: Screen }) {
  const state = useStore(screen.$screen);
  const sessionId = state.sessionId;
  const started = useTeachingStarted(screen);
  return sessionId && isCloudComputer(state) ? (
    <TeachingButton key={sessionId} engine={engine} sessionId={sessionId} onStart={started} />
  ) : null;
}

function ShowWindowKey({ screen }: { screen: Screen }) {
  const state = useStore(screen.$screen);
  const show = showOffered(state, placeWords(state.browser));
  return show ? (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      disabled={state.opening}
      onClick={() => void screen.showBrowser()}
    >
      {show.key}
    </Button>
  ) : null;
}

interface Drawing {
  trouble: string | null;
  note: string | null;
  press: ((event: MouseEvent) => void) | undefined;
  page: ShownPage | null;
  tabs: TabItem[];
  dialog: ShownDialog | null;
  fileChooser: ShownFileChooser | null;
  downloads: DownloadItem[];
  media: ShownMedia | null;
  nav: (action: NavAction, url?: string) => void;
  tabAction: (action: TabOp, tabId?: string, url?: string) => void;
  answerDialog: (accept: boolean, text?: string) => void;
  find: (query: string, forward?: boolean) => void;
  zoom: (level: number) => void;
  uploadFile: (name: string, data: Uint8Array) => void;
  dismissChooser: () => void;
  saveDownload: (id: string) => void;
  mediaAction: (action: MediaOp) => void;
  refusal: GoRefusal | null;
  closed: boolean;
  opening: string | null;
}

function useScreenDrawing(
  engine: EngineClient,
  screen: Screen,
  target: RefObject<HTMLDivElement | null>,
  picture: Picture | null,
  asked: boolean,
  browsingNow = false,
): Drawing {
  const state = useStore(screen.$screen);
  const words = placeWords(state.browser);
  const [clipNote, setClipNote] = useState<string | null>(null);
  const [closed, setClosed] = useState(false);
  const [page, setPage] = useState<ShownPage | null>(null);
  const [tabs, setTabs] = useState<TabItem[]>([]);
  const [dialog, setDialog] = useState<ShownDialog | null>(null);
  const [fileChooser, setFileChooser] = useState<ShownFileChooser | null>(null);
  const [downloads, setDownloads] = useState<DownloadItem[]>([]);
  const [media, setMedia] = useState<ShownMedia | null>(null);
  const [refusal, setRefusal] = useState<GoRefusal | null>(null);
  const [pressedWhileBusy, setPressedWhileBusy] = useState(false);
  const runningTask = (useTasks({ sessionId: state.sessionId }).data?.tasks ?? []).some(
    (task) => task.session_id === state.sessionId && task.status === "running",
  );
  const busy = browsingNow || runningTask;
  const onView = (view: ScreenView) => {
    view.setViewOnly(screen.$screen.get().holder !== "user");
    view.onClipped((way, typed, whole) => setClipNote(clipWords(way, typed, whole)));
    view.onStatus((status) => {
      setClosed(status.chrome === "closed");
      screen.setChromeStatus(status.chrome);
    });
    view.onPage(setPage);
    view.onTabs((nextTabs) => {
      setTabs(nextTabs);
      const active = nextTabs.find((tab) => tab.active)?.id ?? null;
      screen.setActiveTab(active);
    });
    view.onDialog((shown) => setDialog(shown.open ? shown : null));
    view.onFileChooser((shown) => setFileChooser(shown.open ? shown : null));
    view.onDownloads(setDownloads);
    view.onMedia((shown) => setMedia(shown.hasMedia ? shown : null));
    view.onGoRefused((url) => setRefusal({ url }));
  };
  const { problem, view } = useScreenStream(engine, screen, state, target, picture, {
    shared: true,
    onView,
  });
  const [clippedUnder, setClippedUnder] = useState(state.holder);
  if (clippedUnder !== state.holder) {
    setClippedUnder(state.holder);
    setClipNote(null);
    setPressedWhileBusy(false);
  }
  const trouble = screenTrouble(state, problem);
  if (trouble && clipNote) setClipNote(null);

  useEffect(() => view.current?.setViewOnly(state.holder !== "user"), [view, state.holder]);
  const press =
    picture === "page" &&
    state.holder !== "user" &&
    !closed &&
    !state.watching &&
    !state.opening &&
    state.pending === null
      ? (event: MouseEvent) => {
          if (event.button !== 0) return;
          if (busy) setPressedWhileBusy(true);
          else void screen.takeOver(asked);
        }
      : undefined;
  const busyNote = pressedWhileBusy && busy ? words.pressWhileBusy : null;
  const opening = closed && browsingNow && !trouble;
  const closedNote = closed && !opening ? words.closed : null;
  return {
    trouble,
    note: trouble ? null : (clipNote ?? busyNote ?? closedNote),
    press,
    page,
    tabs,
    dialog,
    fileChooser,
    downloads,
    media,
    nav: (action, url) => view.current?.nav(action, url),
    tabAction: (action, tabId, url) => view.current?.tabAction(action, tabId, url),
    answerDialog: (accept, text) => {
      setDialog(null);
      view.current?.answerDialog(accept, text);
    },
    find: (query, forward) => view.current?.find(query, forward),
    zoom: (level) => view.current?.zoom(level),
    uploadFile: (name, data) => {
      setFileChooser(null);
      view.current?.uploadFile(name, data);
    },
    dismissChooser: () => setFileChooser(null),
    saveDownload: (id) => view.current?.saveDownload(id),
    mediaAction: (action) => view.current?.mediaAction(action),
    refusal,
    closed,
    opening: state.opening || opening ? words.opening : null,
  };
}

/** "Opening Atlas's browser…" over the page, the one place it is said: while Show's window opens,
 * and while Atlas browses and its Chrome isn't up yet. */
function OpeningCover({ opening }: { opening: string | null }) {
  return opening ? (
    <p
      role="status"
      className="absolute inset-0 m-0 grid place-items-center bg-paper-2 text-meta text-ink-3"
    >
      {opening}
    </p>
  ) : null;
}

function PageDialogModal({
  dialog,
  held,
  onAnswer,
}: {
  dialog: ShownDialog;
  held: boolean;
  onAnswer: (accept: boolean, text?: string) => void;
}) {
  const [reply, setReply] = useState(dialog.defaultText);
  const [shown, setShown] = useState(dialog);
  if (shown !== dialog) {
    setShown(dialog);
    setReply(dialog.defaultText);
  }
  const heading =
    dialog.kind === "prompt"
      ? "Page prompt"
      : dialog.kind === "confirm" || dialog.kind === "beforeunload"
        ? "Confirm page action"
        : "Page message";
  const hasCancel = dialog.kind !== "alert";
  return (
    <div className="absolute inset-0 z-20 grid place-items-center bg-black/35 p-4">
      <form
        role="dialog"
        aria-modal="true"
        aria-label={heading}
        onSubmit={(event) => {
          event.preventDefault();
          if (held) onAnswer(true, dialog.kind === "prompt" ? reply : "");
        }}
        className="w-full max-w-xs rounded-lg border border-hair-2 bg-paper p-4 shadow-lg"
      >
        <p className="m-0 text-meta font-medium text-ink">{heading}</p>
        {dialog.message && (
          <p className="mt-1.5 mb-0 text-meta break-words text-ink-2">{dialog.message}</p>
        )}
        {dialog.kind === "prompt" && (
          <input
            aria-label="Response"
            value={reply}
            disabled={!held}
            autoFocus
            onChange={(event) => setReply(event.target.value)}
            className="mt-3 w-full rounded border border-hair-2 bg-paper-2 px-2.5 py-1.5 text-meta text-ink outline-none focus-visible:ring-2 focus-visible:ring-grow-line"
          />
        )}
        <div className="mt-4 flex justify-end gap-2">
          {hasCancel && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={!held}
              onClick={() => onAnswer(false)}
            >
              Cancel
            </Button>
          )}
          <Button type="submit" size="sm" disabled={!held}>
            OK
          </Button>
        </div>
      </form>
    </div>
  );
}

interface MenuPoint {
  x: number;
  y: number;
}

function PageContextMenu({
  point,
  canGoBack,
  canGoForward,
  url,
  onNav,
  onClose,
}: {
  point: MenuPoint;
  canGoBack: boolean;
  canGoForward: boolean;
  url: string | null;
  onNav: (action: NavAction, url?: string) => void;
  onClose: () => void;
}) {
  const copy = () => {
    if (!url) return;
    const clip = window.atlas?.clipboard;
    if (clip) clip.writeText(url);
    else if (navigator.clipboard) void navigator.clipboard.writeText(url).catch(() => undefined);
    onClose();
  };
  return (
    <div
      className="absolute inset-0 z-10"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      onContextMenu={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <div
        role="menu"
        aria-label="Page actions"
        style={{ left: point.x, top: point.y }}
        className="absolute min-w-36 rounded-md border border-hair-2 bg-paper py-1 shadow-lg"
      >
        {(
          [
            ["Back", !canGoBack, () => onNav("back")],
            ["Forward", !canGoForward, () => onNav("forward")],
            ["Reload", false, () => onNav("reload")],
          ] as const
        ).map(([label, disabled, run]) => (
          <button
            key={label}
            type="button"
            role="menuitem"
            data-raw="row"
            disabled={disabled}
            onClick={() => {
              run();
              onClose();
            }}
            className="block w-full px-3 py-1.5 text-left text-meta text-ink hover:bg-paper-3 disabled:cursor-default disabled:text-ink-3"
          >
            {label}
          </button>
        ))}
        {url && (
          <button
            type="button"
            role="menuitem"
            data-raw="row"
            onClick={copy}
            className="block w-full border-t border-hair-2 px-3 py-1.5 text-left text-meta text-ink hover:bg-paper-3"
          >
            Copy address
          </button>
        )}
      </div>
    </div>
  );
}

function PageBody({
  engine,
  screen,
  expanded,
  asked,
  browsingNow,
}: {
  engine: EngineClient;
  screen: Screen;
  expanded: boolean;
  asked: boolean;
  browsingNow: boolean;
}) {
  const state = useStore(screen.$screen);
  const target = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const whyId = useId();
  const [menu, setMenu] = useState<MenuPoint | null>(null);
  const [draggingFile, setDraggingFile] = useState(false);
  const {
    trouble,
    note,
    press,
    page,
    tabs,
    dialog,
    fileChooser,
    downloads,
    media,
    nav,
    tabAction,
    answerDialog,
    find,
    zoom,
    uploadFile,
    dismissChooser,
    saveDownload,
    mediaAction,
    refusal,
    closed,
    opening,
  } = useScreenDrawing(engine, screen, target, "page", asked, browsingNow);
  const words = placeWords(state.browser);
  const held = state.holder === "user";
  if (!held && (menu || draggingFile)) {
    setMenu(null);
    setDraggingFile(false);
  }
  const dropFile = async (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDraggingFile(false);
    if (!held) return;
    const dropped = event.dataTransfer.files[0];
    if (!dropped || dropped.size > MAX_FILE_BYTES) return;
    const bytes = new Uint8Array(await dropped.arrayBuffer());
    uploadFile(dropped.name, bytes);
  };
  const currentUrl = page?.url ?? state.pageUrl;
  const foot =
    trouble ?? note ?? watchLine(state, words) ?? (closed || opening ? null : words.footWatching);
  const show = showOffered(state, words);
  const openMenu = (event: MouseEvent<HTMLDivElement>) => {
    if (!held) return;
    event.preventDefault();
    const box = frame.current?.getBoundingClientRect();
    if (!box) return;
    const x = Math.max(4, Math.min(event.clientX - box.left, Math.max(4, box.width - 156)));
    const y = Math.max(4, Math.min(event.clientY - box.top, Math.max(4, box.height - 148)));
    setMenu({ x, y });
  };
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <TabStrip tabs={tabs} held={held} onTabAction={tabAction} />
      <BrowserBar
        url={currentUrl}
        held={held}
        canGoBack={page?.back ?? false}
        canGoForward={page?.forward ?? false}
        refusal={refusal}
        onNav={nav}
        onFind={find}
        onZoom={zoom}
        media={media}
        onMediaAction={mediaAction}
        onOpenWindow={show ? () => void screen.showBrowser() : undefined}
      />
      <div
        ref={frame}
        onContextMenu={openMenu}
        onDragOver={(event) => {
          if (!held || !event.dataTransfer.types.includes("Files")) return;
          event.preventDefault();
          setDraggingFile(true);
        }}
        onDragLeave={() => setDraggingFile(false)}
        onDrop={(event) => void dropFile(event)}
        className="relative min-h-0 flex-1 overflow-hidden bg-paper-2"
      >
        <div
          ref={target}
          data-holder={state.holder}
          aria-label={words.picture ?? undefined}
          onMouseDown={press}
          className={cn("absolute inset-0", held && "ring-1 ring-inset ring-grow-line")}
        />
        <OpeningCover opening={opening} />
        {draggingFile && held && (
          <div className="pointer-events-none absolute inset-0 z-10 grid place-items-center bg-black/35 text-meta font-medium text-white">
            Drop file to upload
          </div>
        )}
        {dialog && <PageDialogModal dialog={dialog} held={held} onAnswer={answerDialog} />}
        {fileChooser && held && (
          <FileChooserModal chooser={fileChooser} onUpload={uploadFile} onCancel={dismissChooser} />
        )}
        {menu && (
          <PageContextMenu
            point={menu}
            canGoBack={page?.back ?? false}
            canGoForward={page?.forward ?? false}
            url={currentUrl}
            onNav={nav}
            onClose={() => setMenu(null)}
          />
        )}
      </div>
      <DownloadsStrip downloads={downloads} onSave={saveDownload} />
      {(foot || show) && (
        <div
          className={cn(
            "flex flex-none items-baseline gap-3 border-t border-hair-2 bg-paper-2 px-3.5 text-faint text-ink-3",
            expanded ? "py-1.5" : "py-2",
          )}
        >
          {foot && (
            <p role="status" className="m-0 min-w-0 flex-1">
              {foot}
            </p>
          )}
          {show && (
            <Button
              type="button"
              variant="link"
              className="ml-auto flex-none"
              title={show.why}
              aria-describedby={whyId}
              disabled={state.opening}
              onClick={() => void screen.showBrowser()}
            >
              {show.key}
            </Button>
          )}
          {show && (
            <span id={whyId} className="sr-only">
              {show.why}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

/** `browsingNow`: Atlas is browsing right now, as the chat's entry is lit for it, and its
 * Chrome can start; only then does a closed Atlas's browser say it is opening. */
export function ScreenBody({
  engine,
  screen,
  expanded = false,
  asked = false,
  browsingNow = false,
}: {
  engine: EngineClient;
  screen: Screen;
  expanded?: boolean;
  asked?: boolean;
  browsingNow?: boolean;
}) {
  const state = useStore(screen.$screen);
  const picture = pictureOf(state);
  return picture === "page" ? (
    <PageBody
      key={state.sessionId ?? "none"}
      engine={engine}
      screen={screen}
      expanded={expanded}
      asked={asked}
      browsingNow={browsingNow}
    />
  ) : (
    <DesktopBody engine={engine} screen={screen} expanded={expanded} asked={asked} />
  );
}

function DesktopBody({
  engine,
  screen,
  expanded,
  asked,
}: {
  engine: EngineClient;
  screen: Screen;
  expanded: boolean;
  asked: boolean;
}) {
  const state = useStore(screen.$screen);
  const target = useRef<HTMLDivElement>(null);
  const picture = pictureOf(state);
  const { trouble, note, press } = useScreenDrawing(engine, screen, target, picture, asked);
  const words = placeWords(state.browser);
  if (!picture)
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        <p
          role="status"
          className="m-0 flex-none border-b border-hair-2 px-3.5 py-2 text-faint text-ink-3"
        >
          {hiddenLine(state, words, trouble)}
        </p>
      </div>
    );
  const foot = trouble ?? note ?? watchLine(state, words);
  const route = routeWords(state);
  const show = showOffered(state, words);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div
        className={cn(
          'bg-ink p-2 [:root[data-theme="dark"]_&]:bg-paper',
          expanded ? "relative min-h-0 flex-1" : "flex-none",
        )}
      >
        <div
          ref={target}
          data-holder={state.holder}
          aria-label={words.picture ?? undefined}
          onMouseDown={press}
          className={cn(
            "bg-black",
            expanded ? "absolute inset-2" : "aspect-[16/10] w-full",
            state.holder === "user" && "outline-2 outline-offset-2 outline-grow",
          )}
        />
      </div>
      {(foot || route || show) && (
        <div
          className={cn(
            "flex flex-none items-baseline gap-x-3 gap-y-1 border-t border-hair-2 px-3.5 py-2 text-faint text-ink-3",
            show && "flex-wrap",
          )}
        >
          {foot && (
            <p role="status" className="m-0 min-w-0">
              {foot}
            </p>
          )}
          {route && <p className="m-0 ml-auto flex-none">{route}</p>}
          {show && (
            <p className="m-0 ml-auto flex-none">
              {show.why}{" "}
              <Button
                type="button"
                variant="link"
                disabled={state.opening}
                onClick={() => void screen.showBrowser()}
              >
                {show.key}
              </Button>
            </p>
          )}
        </div>
      )}
    </div>
  );
}

export function ScreenPane({ engine, screen }: { engine: EngineClient; screen: Screen }) {
  const state = useStore(screen.$screen);
  const target = useRef<HTMLDivElement>(null);
  const picture = pictureOf(state);
  const tasks = useTasks({ sessionId: state.sessionId }).data?.tasks ?? [];
  const waiting = tasks.some(
    (t) =>
      t.session_id === state.sessionId && t.status === "waiting" && t.wait_reason === "sign-in",
  );
  const {
    trouble,
    note,
    press,
    page,
    tabs,
    dialog,
    media,
    nav,
    tabAction,
    answerDialog,
    find,
    zoom,
    mediaAction,
    refusal,
    opening,
  } = useScreenDrawing(engine, screen, target, state.showing ? picture : null, waiting);
  const words = placeWords(state.browser);
  const held = state.holder === "user";
  const status =
    picture === "page"
      ? (trouble ?? note ?? watchLine(state, words) ?? state.text)
      : picture
        ? (trouble ?? note ?? state.text)
        : hiddenLine(state, words, trouble);

  const route = routeWords(state);

  if (!state.showing) {
    const note = state.computer !== "ready" ? state.text : null;
    return state.available ? (
      <div className="screen-hidden">
        {note && (
          <p className="screen-note" role="status" aria-label={words.name}>
            {note}
          </p>
        )}
        <Button type="button" variant="soft" size="sm" onClick={screen.show}>
          Show the Screen
        </Button>
      </div>
    ) : null;
  }
  return (
    <aside aria-label="Screen" className="screen-pane">
      <header className="screen-head">
        <div className="min-w-0">
          <p className="screen-title">
            {state.pageTitle ?? (isCloudComputer(state) ? "The cloud computer" : words.name)}
          </p>
          {state.pageUrl && <p className="screen-url">{state.pageUrl}</p>}
        </div>
        <div className="screen-actions">
          <ScreenTeaching engine={engine} screen={screen} />
          {state.holder === "user" ? (
            <Button
              type="button"
              size="sm"
              disabled={state.pending !== null}
              aria-busy={state.pending === "handBack" || undefined}
              onClick={() => void screen.handBack()}
            >
              Hand back
            </Button>
          ) : (
            <Button
              type="button"
              size="sm"
              disabled={state.opening || state.pending !== null}
              aria-busy={state.pending === "takeOver" || undefined}
              onClick={() => void screen.takeOver(waiting)}
            >
              {words.takeOver}
            </Button>
          )}
          <ShowWindowKey screen={screen} />
          <Button type="button" variant="ghost" size="sm" onClick={screen.close}>
            Close
          </Button>
        </div>
      </header>
      {picture === "page" && (
        <>
          <TabStrip tabs={tabs} held={held} onTabAction={tabAction} />
          <BrowserBar
            url={page?.url ?? state.pageUrl}
            held={held}
            canGoBack={page?.back ?? false}
            canGoForward={page?.forward ?? false}
            refusal={refusal}
            onNav={nav}
            onFind={find}
            onZoom={zoom}
            media={media}
            onMediaAction={mediaAction}
            onOpenWindow={() => void screen.showBrowser()}
          />
        </>
      )}
      {picture && (
        <div className="relative flex min-h-0 flex-1">
          <div
            ref={target}
            className="screen-view"
            data-holder={state.holder}
            aria-label={words.picture ?? undefined}
            onMouseDown={press}
          />
          <OpeningCover opening={opening} />
          {dialog && <PageDialogModal dialog={dialog} held={held} onAnswer={answerDialog} />}
        </div>
      )}
      {status && (
        <p className="screen-status" role="status">
          {status}
        </p>
      )}
      {route && <p className="screen-status">{route}</p>}
    </aside>
  );
}

type Watched = Pick<ScreenState, "holder" | "watching" | "inWindow">;

/** No second window while one is shown. */
function showOffered({ watching, inWindow }: Watched, words: PlaceWords) {
  return watching || inWindow ? null : words.showWindow;
}

function watchLine({ holder, watching, inWindow }: Watched, words: PlaceWords) {
  if (holder === "user") return (inWindow && words.heldInWindow) || words.userHolds;
  return (watching && words.watching) || null;
}

function hiddenLine(state: Watched, words: PlaceWords, trouble: string | null) {
  return trouble ?? watchLine(state, words) ?? words.atlasHolds;
}
