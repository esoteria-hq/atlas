// The user's sessions in the rail, newest first, at most fifteen, the one open keeping a row.
// Ported from old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx `RailSessions`.
import { useStore } from "@nanostores/react";
import { use, useEffect, useId, useRef, useState } from "react";
import type { SessionListEntry } from "../../../contract/generated";
import { MARKS_EVERY_MS, useSessionMarks } from "../../api/chat-extras";
import { EngineContext } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { OutOfDateNote } from "../../components/out-of-date";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { toast } from "../../components/toast";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { usePinnedChats } from "../../store/pinned-chats";
import { isFresh, loadSeen, saveSeen, type Seen, seenNow } from "../../store/seen";
import {
  mergeRemoteSeen,
  togglePinnedChatSynced,
  usePublishUnreadConversations,
  useRemoteSeen,
  useSyncActiveRead,
} from "../../store/sync-state";
import { useChatStores } from "./chat-context";
import { CodeRailSection } from "./CodeRailSection";
import { RenameField } from "./RenameField";
import { SessionMenu } from "./SessionMenu";
import { NAME_LANDED, sessionName, useNameLanded } from "./session-name";
import { every, nextFrame } from "../../lib/timers";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";
import { RailIcon } from "../shell/RailIcon";

const RAIL_SESSIONS = 15;

const CHAT_TITLE = "min-w-0 flex-1 truncate";

export function RailSessions({
  folded,
  mode = "chat",
}: {
  folded: boolean;
  mode?: "chat" | "code";
}) {
  const stores = useChatStores();
  const {
    ref: rowsRef,
    onKeyDown: onRowKey,
    onFocus: onRowFocus,
  } = useRovingList<HTMLDivElement>();
  const navigator = useNavigator();
  const engine = use(EngineContext);
  const nav = useStore(navigator.$nav);
  const list = useStore(stores.sessions.$sessions);
  const openSessionId = useStore(stores.chat.$sessionId);
  const nonTeammateSessions = list.sessions.filter((session) => !session.teammate_id);
  const remoteSeen = useRemoteSeen();
  const here = nav.section === "session" ? openSessionId : null;
  const [seen, setSeen] = useState(loadSeen);
  const [showAll, setShowAll] = useState(false);
  const pinned = usePinnedChats();
  const merged = mergeRemoteSeen(seen, remoteSeen);
  const next = seenNow(merged, nonTeammateSessions, here);
  if (!seenEqual(seen, next)) setSeen(next);
  useEffect(() => saveSeen(seen), [seen]);
  const hereEntry = here ? nonTeammateSessions.find((session) => session.id === here) : null;
  useSyncActiveRead(engine, here, hereEntry ? hereEntry.last_activity_at : null, next.since);
  const togglePin = togglePinnedChatSynced;
  useEffect(() => {
    if (list.problem) toast(list.problem);
  }, [list.problem]);

  // Null where this Atlas doesn't mark sessions.
  const { marks, outOfDate } = useSessionMarks();
  // A mark changes as Atlas starts or ends work in any chat, the open one or not: read the list
  // again then, so a reply it finished elsewhere shows at once.
  // Compared by value: before the first read the marks are a fresh empty object each render.
  const marksSaid = marks && JSON.stringify(marks);
  const refreshList = stores.sessions.refresh;
  useEffect(() => {
    if (marksSaid) refreshList();
  }, [marksSaid, refreshList]);
  const working = marks !== null && Object.values(marks).includes("working");
  useEffect(() => {
    if (!working) return;
    return every(MARKS_EVERY_MS, refreshList);
  }, [working, refreshList]);
  const ordered = orderWithPins(nonTeammateSessions, pinned);
  // Atlas Code threads sit in their own section, by repository; Chats keeps the rest.
  const codeRows = ordered.filter((s) => s.code !== null && s.code !== undefined);
  const chatRows = ordered.filter((s) => !s.code);
  const rows = showAll ? chatRows : railRows(chatRows, here);
  const hasMore = chatRows.length > RAIL_SESSIONS;
  const startNew = () => {
    stores.chat.startNew();
    navigator.go("session");
  };
  const freshOf = (session: SessionListEntry) =>
    isFresh(session, next, here, marks?.[session.id] ?? null);
  usePublishUnreadConversations(nonTeammateSessions.filter(freshOf).length);
  const waitsOf = (session: SessionListEntry) => marks?.[session.id] === "needsYou";
  if (folded)
    return (
      <FoldedChats
        rows={showAll ? ordered : railRows(ordered, here)}
        here={here}
        freshOf={freshOf}
        waitsOf={waitsOf}
        onNew={startNew}
        onOpen={(id) => navigator.go("session", { id })}
      />
    );
  if (mode === "code")
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        <CodeRailSection codeSessions={codeRows} here={here} freshOf={freshOf} waitsOf={waitsOf} />
        {outOfDate && <OutOfDateNote className="px-2.5 pt-1.5" />}
      </div>
    );
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-none items-center pt-4 pb-1.5 pl-2.5">
        <div id="rail-sessions" className="label">
          Chats
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          className="ml-auto"
          aria-label="Start a new chat"
          title="New chat"
          onClick={startNew}
        >
          <RailIcon name="plus" size="s" />
        </Button>
      </div>
      {outOfDate && <OutOfDateNote className="px-2.5 pb-1.5" />}
      {/* Until the engine has answered, the list's place, never an empty list. */}
      {!list.loaded && rows.length === 0 && (
        <div aria-hidden="true" data-chats-reading="" className="flex flex-col gap-3 px-2.5 py-2">
          {["w-3/4", "w-1/2", "w-2/3"].map((width) => (
            <span key={width} className={cn("h-2.5 rounded-full bg-paper-3", width)} />
          ))}
        </div>
      )}
      {rows.length > 0 && (
        <div
          data-rail-chats=""
          className="-mx-2.5 min-h-0 flex-1 overflow-y-auto px-2.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          <div
            ref={rowsRef}
            onKeyDown={onRowKey}
            onFocus={onRowFocus}
            role="group"
            aria-labelledby="rail-sessions"
            className="flex flex-col gap-px"
          >
            {rows.map((session) => (
              <SessionRow
                key={session.id}
                session={session}
                current={session.id === here}
                fresh={freshOf(session)}
                waits={waitsOf(session)}
                pinned={pinned.includes(session.id)}
                onTogglePin={() => togglePin(session.id)}
              />
            ))}
          </div>
          {hasMore && (
            <button
              data-raw="row"
              type="button"
              onClick={() => setShowAll((open) => !open)}
              className="mt-1 flex h-[28px] w-full items-center justify-between rounded-lg px-2.5 text-left text-faint font-medium text-ink-3 hover:bg-paper-3 hover:text-ink"
            >
              <span>{showAll ? "Show fewer" : `All chats (${chatRows.length})`}</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export function FoldedChats({
  rows,
  here,
  freshOf,
  waitsOf,
  onNew,
  onOpen,
}: {
  rows: readonly SessionListEntry[];
  here: string | null;
  freshOf: (session: SessionListEntry) => boolean;
  waitsOf: (session: SessionListEntry) => boolean;
  onNew: () => void;
  onOpen: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const chose = useRef<PressNote | null>(null);
  const unread = rows.filter(freshOf).length;
  const name = unread ? `Chats, ${unread} unread` : "Chats";
  return (
    <div className="flex flex-none flex-col pt-2 [@media(max-height:674px)]:pt-1.5">
      <DropdownMenu open={open} onOpenChange={setOpen}>
        <DropdownMenuTrigger asChild>
          <button
            data-raw="tab"
            type="button"
            aria-label={name}
            title="Chats"
            data-rail-chats-mark=""
            data-rail-here={here ? "" : undefined}
            onKeyDown={(event) => {
              if (event.key !== "ArrowRight") return;
              event.preventDefault();
              setOpen(true);
            }}
            className={cn(
              "flex h-[31px] w-full items-center justify-center rounded-[10px] text-ink-2 transition-colors duration-150 [@media(max-height:760px)]:h-[29px] [@media(max-height:674px)]:h-7!",
              "hover:bg-ink/[0.045] hover:text-ink",
              here && "bg-paper-2 text-ink shadow-(--shadow-sheet) hover:bg-paper-2",
            )}
          >
            <span className="relative inline-flex" data-unread={unread > 0 ? "" : undefined}>
              <RailIcon
                name="chat"
                {...(unread > 0
                  ? { className: "text-ink [stroke-width:2.25] [&_*]:[stroke-width:2.25]" }
                  : {})}
              />
            </span>
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          look="rail"
          side="right"
          align="start"
          aria-label="Chats"
          className="max-h-[min(480px,calc(100vh-24px))] w-[240px] overflow-y-auto"
          onCloseAutoFocus={(event) => {
            const press = chose.current;
            if (!press) return;
            chose.current = null;
            event.preventDefault();
            toComposer(press);
          }}
        >
          <DropdownMenuItem
            onSelect={() => {
              chose.current = notePress();
              onNew();
            }}
          >
            <RailIcon name="plus" size="s" />
            New chat
          </DropdownMenuItem>
          {rows.map((session) => {
            const fresh = freshOf(session);
            const waits = waitsOf(session);
            const title = sessionName(session);
            return (
              <DropdownMenuItem
                key={session.id}
                aria-current={session.id === here ? "page" : undefined}
                aria-label={waits ? `${title}, waits on you` : title}
                onSelect={() => {
                  chose.current = notePress();
                  onOpen(session.id);
                }}
                className={cn(
                  "min-w-0",
                  fresh && "font-medium text-ink",
                  !session.title && "text-ink-3",
                )}
              >
                {session.code ? <Icon name="eng" size="xs" /> : <RailIcon name="chat" size="s" />}
                <span className={CHAT_TITLE}>{title}</span>
              </DropdownMenuItem>
            );
          })}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

const COMPOSER_FRAMES = 30;

function toComposer(press: PressNote, frames = COMPOSER_FRAMES): void {
  nextFrame(() => {
    const field = document.querySelector<HTMLElement>('main textarea[aria-label="Message Atlas"]');
    if (!focusFree(document.querySelector("main"), press)) return;
    if (field) {
      if (document.activeElement !== field) field.focus({ preventScroll: true });
      return;
    }
    if (frames > 0) toComposer(press, frames - 1);
  });
}

function orderWithPins(
  listed: readonly SessionListEntry[],
  pinned: readonly string[],
): SessionListEntry[] {
  if (pinned.length === 0) return [...listed];
  const pinSet = new Set(pinned);
  const top: SessionListEntry[] = [];
  const rest: SessionListEntry[] = [];
  for (const session of listed) {
    if (pinSet.has(session.id)) top.push(session);
    else rest.push(session);
  }
  return [...top, ...rest];
}

function railRows(listed: readonly SessionListEntry[], here: string | null): SessionListEntry[] {
  const rows = listed.slice(0, RAIL_SESSIONS);
  const open = here && !rows.some((s) => s.id === here) && listed.find((s) => s.id === here);
  return open ? [...rows.slice(0, RAIL_SESSIONS - 1), open] : rows;
}

function seenEqual(a: Seen, b: Seen): boolean {
  if (a === b) return true;
  if (a.since !== b.since) return false;
  const aKeys = Object.keys(a.at);
  const bKeys = Object.keys(b.at);
  if (aKeys.length !== bKeys.length) return false;
  return aKeys.every((key) => a.at[key] === b.at[key]);
}

function SessionRow({
  session,
  current,
  fresh,
  waits,
  pinned,
  onTogglePin,
}: {
  session: SessionListEntry;
  current: boolean;
  fresh: boolean;
  waits: boolean;
  pinned: boolean;
  onTogglePin: () => void;
}) {
  const { sessions } = useChatStores();
  const navigator = useNavigator();
  const [renaming, setRenaming] = useState(false);
  const [menu, setMenu] = useState(false);
  const freshId = useId();
  const name = sessionName(session);
  const landed = useNameLanded(session.title);

  // content-visibility skips rows out of view; the clip margin keeps their focus ring whole.
  return (
    <div className="group/row relative flex items-center [contain-intrinsic-size:auto_30px] [content-visibility:auto] [overflow-clip-margin:8px]">
      {renaming ? (
        <RenameField
          name={name}
          onDone={(title) => {
            setRenaming(false);
            if (title && title !== name) sessions.rename(session.id, title);
          }}
        />
      ) : (
        <button
          data-raw="tab"
          type="button"
          {...ROVING_ROW}
          aria-label={waits ? `${name}, waits on you` : name}
          aria-current={current ? "page" : undefined}
          aria-describedby={fresh ? freshId : undefined}
          onClick={() => navigator.go("session", { id: session.id })}
          onDoubleClick={() => setMenu(true)}
          onContextMenu={(event) => {
            event.preventDefault();
            setMenu(true);
          }}
          onKeyDown={(event) => {
            if (event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey)) {
              event.preventDefault();
              setMenu(true);
            }
          }}
          className={cn(
            "flex h-[30px] w-full min-w-0 items-center gap-2.5 rounded-lg px-2.5 text-left text-meta text-ink-2 hover:bg-paper-3 hover:text-ink",
            // The window refocuses the picked chat as it comes forward; an outline would frame it.
            "focus-visible:bg-paper-3 focus-visible:text-ink focus-visible:shadow-[inset_0_0_0_1px_var(--color-hair)] focus-visible:outline-none",
            current &&
              "bg-paper-2 text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:bg-paper-2",
          )}
        >
          <span
            className={cn(
              CHAT_TITLE,
              fresh && "font-bold text-ink",
              !session.title && "text-ink-3",
              landed && NAME_LANDED,
            )}
            title={name}
          >
            {pinned && (
              <span aria-hidden="true" className="mr-1 text-ink-3">
                •
              </span>
            )}
            {name}
          </span>
        </button>
      )}
      {fresh && (
        <span id={freshId} hidden>
          Something new
        </span>
      )}
      {!renaming && (
        <SessionMenu
          session={session}
          current={current}
          pinned={pinned}
          onTogglePin={onTogglePin}
          onRename={() => setRenaming(true)}
          open={menu}
          onOpenChange={setMenu}
        />
      )}
    </div>
  );
}
