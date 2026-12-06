// The user's sessions in the rail (old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx
// `RailSessions`): newest first, at most fifteen (the rest are a ⌘K search away), the one open
// keeping a row. One with a reply of Atlas's the user hasn't seen, or, where this Atlas marks
// sessions, a question or card waiting on them, has its name in bold, though Atlas still works
// there. Only one whose mark says Atlas is stopped on the user wears the pause
// bars too, so bold alone means something new. The list is read again whenever a mark changes and,
// while Atlas works anywhere, every few seconds, so a message in another chat shows at once. One
// not yet named reads "New chat" in muted ink until its name lands, which fades in. The + beside
// the word Chats opens a fresh one; a screen reader hears it as "Start a new chat", so it never
// shares a name with a chat not yet named, while its tooltip still reads New chat. Its ⋯ renames
// it in place or deletes it once the user confirms. The chats scroll inside themselves, with one
// fading row at whichever edge has a row cut
// or hidden beyond it. A folded rail shows one Chats mark, whose menu, in the rail's menu look,
// lists New chat and the same rows. The rail's icons and pause mark are the rail's own
// (`shell/RailIcon.tsx`).
import { useStore } from "@nanostores/react";
import { useEffect, useId, useRef, useState } from "react";
import type { SessionListEntry } from "../../../contract/generated";
import { MARKS_EVERY_MS, useSessionMarks } from "../../api/chat-extras";
import { FadeScroll } from "../../components/fade-scroll";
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
import { isFresh, loadSeen, saveSeen, seenNow } from "../../store/seen";
import { useChatStores } from "./chat-context";
import { RenameField } from "./RenameField";
import { SessionMenu } from "./SessionMenu";
import { NAME_LANDED, sessionName, useNameLanded } from "./session-name";
import { every, nextFrame } from "../../lib/timers";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";
import { RailIcon, StoppedMark } from "../shell/RailIcon";

/** How many sessions the rail lists. */
const RAIL_SESSIONS = 15;

/** A chat's name in the rail and its overflow menu: a long one fades out over 48 px at the row's
 * edge, long enough that it never reads as cut mid-word, and never ends in "…". */
const NAME_FADE =
  "min-w-0 flex-1 overflow-hidden whitespace-nowrap [mask-image:linear-gradient(to_right,#000_calc(100%-48px),transparent)]";

export function RailSessions({ folded }: { folded: boolean }) {
  const stores = useChatStores();
  // The chats walk by arrow: one Tab stop for them all.
  const {
    ref: rowsRef,
    onKeyDown: onRowKey,
    onFocus: onRowFocus,
  } = useRovingList<HTMLDivElement>();
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const list = useStore(stores.sessions.$sessions);
  const chat = useStore(stores.chat.$chat);
  const here = nav.section === "session" ? chat.sessionId : null;
  const [seen, setSeen] = useState(loadSeen);
  const next = seenNow(seen, list.sessions, here);
  if (next !== seen) setSeen(next);
  useEffect(() => saveSeen(seen), [seen]);
  // A change the engine refused says why.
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
  // While Atlas works anywhere it may send a message mid-job, which changes no mark: read the list
  // as often as the marks, so that chat turns bold as the message lands.
  const working = marks !== null && Object.values(marks).includes("working");
  useEffect(() => {
    if (!working) return;
    return every(MARKS_EVERY_MS, refreshList);
  }, [working, refreshList]);
  const rows = railRows(list.sessions, here);
  const startNew = () => {
    stores.chat.startNew();
    navigator.go("session");
  };
  const freshOf = (session: SessionListEntry) =>
    isFresh(session, seen, here, marks?.[session.id] ?? null);
  const waitsOf = (session: SessionListEntry) => marks?.[session.id] === "needsYou";
  if (folded)
    return (
      <FoldedChats
        rows={rows}
        here={here}
        freshOf={freshOf}
        waitsOf={waitsOf}
        onNew={startNew}
        onOpen={(id) => navigator.go("session", { id })}
      />
    );
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* New chat sits beside the word, there before the first chat too: a fresh chat is a click
          away from any page (live 2026-10-22). */}
      <div className="flex flex-none items-center pt-4 pb-1.5 pl-2.5">
        <div id="rail-sessions" className="label">
          Chats
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          className="ml-auto"
          data-fade-row=""
          aria-label="Start a new chat"
          title="New chat"
          onClick={startNew}
        >
          <RailIcon name="plus" size="s" />
        </Button>
      </div>
      {outOfDate && <OutOfDateNote className="px-2.5 pb-1.5" />}
      {/* R117: until the engine has answered, the list's place, never an empty list. */}
      {!list.loaded && rows.length === 0 && (
        <div aria-hidden="true" data-chats-reading="" className="flex flex-col gap-3 px-2.5 py-2">
          {["w-3/4", "w-1/2", "w-2/3"].map((width) => (
            <span key={width} className={cn("h-2.5 rounded-full bg-paper-3", width)} />
          ))}
        </div>
      )}
      {rows.length > 0 && (
        // The chats' own scroll (R81, R213): the rail's one fade, at whichever edge has more.
        <FadeScroll data-rail-chats="" className="-mx-2.5 flex-1 px-2.5">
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
              />
            ))}
          </div>
        </FadeScroll>
      )}
    </div>
  );
}

/** A folded rail's chats (R81): one mark under the pages, named Chats (and how many are unread,
 * with the folded pages' ink dot), whose menu opens beside it: New chat, then the rows the open
 * rail lists, in its order, an unread one in weight 500, the open one current. Arrows walk it,
 * Return opens, Escape closes it back to the mark. */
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
  /** Atlas is stopped on the user there: the pause bars. */
  waitsOf: (session: SessionListEntry) => boolean;
  onNew: () => void;
  onOpen: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  // R140 (G3, W7): a chat chosen here arrives with focus in its composer, as from the open rail;
  // the menu does not hand focus back to this mark as it closes on the choice. What held focus at
  // the choice, for the rule the composer's wait takes.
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
            data-fade-row=""
            data-rail-here={here ? "" : undefined}
            onKeyDown={(event) => {
              if (event.key !== "ArrowRight") return;
              event.preventDefault();
              setOpen(true);
            }}
            className={cn(
              // 10.21 ruling 2: the open rail's row heights (RAIL_ROW); R211 (10.21 G4): 28 px at 674
              // px of window height and under, as the folded rail's other rows.
              "flex h-[31px] w-full items-center justify-center rounded-[10px] text-ink-2 transition-colors duration-150 [@media(max-height:760px)]:h-[29px] [@media(max-height:674px)]:h-7!",
              "hover:bg-ink/[0.045] hover:text-ink",
              here && "bg-paper-2 text-ink shadow-(--shadow-sheet) hover:bg-paper-2",
            )}
          >
            {/* R107: unread is weight, as on rows, never a dot: the mark goes to ink at the
                heavier stroke while a chat is unread; the count stays in its name. */}
            <span className="relative inline-flex" data-unread={unread > 0 ? "" : undefined}>
              <RailIcon
                name="chat"
                className={
                  unread > 0 ? "text-ink [stroke-width:2.25] [&_*]:[stroke-width:2.25]" : undefined
                }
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
                <RailIcon name="chat" size="s" />
                <span className={NAME_FADE}>{title}</span>
                {waits && <StoppedMark />}
              </DropdownMenuItem>
            );
          })}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

/** How many frames a chat chosen from the folded menu waits for its composer to be drawn. */
const COMPOSER_FRAMES = 30;

/** Puts focus in the chat's composer once the chosen chat has drawn it (R140): each frame, for a
 * half second at most, until focus is in it or something else already took it, the page or the
 * user (the rule for a wait the choice began, `focusFree`). */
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

/** At most fifteen in the engine's order; the session open keeps a row. */
function railRows(listed: readonly SessionListEntry[], here: string | null): SessionListEntry[] {
  const rows = listed.slice(0, RAIL_SESSIONS);
  const open = here && !rows.some((s) => s.id === here) && listed.find((s) => s.id === here);
  return open ? [...rows.slice(0, RAIL_SESSIONS - 1), open] : rows;
}

function SessionRow({
  session,
  current,
  fresh,
  waits,
}: {
  session: SessionListEntry;
  /** The session on the Session page now. */
  current: boolean;
  /** Bold: something of Atlas's there the user hasn't seen. */
  fresh: boolean;
  /** The pause bars: the session's mark says Atlas is stopped on the user there. */
  waits: boolean;
}) {
  const { sessions } = useChatStores();
  const navigator = useNavigator();
  const [renaming, setRenaming] = useState(false);
  const [menu, setMenu] = useState(false);
  const freshId = useId();
  const name = sessionName(session);
  const landed = useNameLanded(session.title);

  // A row scrolled out of a short window is skipped until it nears view; the clip margin keeps the
  // focus ring, drawn outside the row, whole. Rows sit on whole pixels, so nothing redraws apart.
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
          data-fade-row=""
          type="button"
          {...ROVING_ROW}
          aria-label={waits ? `${name}, waits on you` : name}
          aria-current={current ? "page" : undefined}
          aria-describedby={fresh ? freshId : undefined}
          onClick={() => navigator.go("session", { id: session.id })}
          // Rename and Delete: a double-click or right-click on the chat, or its menu key.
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
            // A quiet keyboard mark, not the page's ink outline: the window gives focus back to the
            // chat picked when it's brought forward, which would frame it in black.
            "focus-visible:bg-paper-3 focus-visible:text-ink focus-visible:shadow-[inset_0_0_0_1px_var(--color-hair)] focus-visible:outline-none",
            current &&
              "bg-paper-2 text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:bg-paper-2",
          )}
        >
          {/* A chat is its name alone, no mark before it (the sidebar mockup). Something new in
              it: its name in full ink and weight, no dot (the user, 2026-11-06: "just bold is
              enough") and no word beside it (live 2026-10-22: "needs you" and "working" were one
              thing too many). */}
          <span
            className={cn(
              NAME_FADE,
              fresh && "font-bold text-ink",
              !session.title && "text-ink-3",
              landed && NAME_LANDED,
            )}
            title={name}
          >
            {name}
          </span>
          {/* Stopped on the user (REDESIGN-R5 15.9). */}
          {waits && <StoppedMark />}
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
          onRename={() => setRenaming(true)}
          open={menu}
          onOpenChange={setMenu}
        />
      )}
    </div>
  );
}
