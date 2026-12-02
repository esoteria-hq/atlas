// A long chat's messages, drawn only in view and a few spare (Legend List, as Atlas's other long
// lists and T3 Code's chat timeline): a chat past `LONG_LIST` messages hands them here. It opens
// at the newest words and follows them while the user reads at the end, leaves the user where
// they are once they've scrolled up, and keeps the message they read in place when earlier ones
// load above. It scrolls the chat's own scroller, or the page on a narrow window, as the chat does.
// What sits above the messages (the earlier ones' button) and after them (the task's progress and
// asks) are the list's header and footer, always drawn, as is every message with a card still
// waiting. Each message says where it stands among them all (`usePlace`), since most aren't drawn.
import {
  LegendList,
  type LegendListRef,
  type MaintainScrollAtEndOptions,
} from "@legendapp/list/react";
import {
  type ReactNode,
  type RefObject,
  type SyntheticEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import { Placed, placesOf, SPARE_PX, useScroller } from "../../components/long-list";
import type { TranscriptMessage } from "../../store/chat";
import { holdsWaitingCard, useAskingCalls } from "./waiting-cards";

/** A message's height before it is measured (px). */
const ESTIMATE = 120;

/** What keeps the chat at its end while the user reads there: a new message, a reply growing as
 * it streams, the footer growing (a plan, a question), the window resized. */
const FOLLOW = {
  animated: false,
  on: { dataChange: true, itemLayout: true, footerLayout: true, layout: true },
} as const satisfies MaintainScrollAtEndOptions;

/** How close to its end a chat may be scrolled, as a share of what it shows, and still count as
 * the user reading its newest words: one rule for a chat drawn whole and a long one. */
export const AT_END = 0.2;

/** Whether `scroller` shows its end, or near enough to it (`AT_END`). */
export const showsEnd = (scroller: HTMLElement) =>
  scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <=
  AT_END * scroller.clientHeight;

/** Where the user reads in a chat drawn whole: at its end, or at a message, `top` px below the
 * top of what they see (above it when negative). */
export type ReadingPlace = { kind: "end" } | { kind: "at"; id: string; top: number };

export function LongChat({
  sessionId,
  startAt,
  messages,
  draw,
  header,
  footer,
  editing,
}: {
  sessionId: string | null;
  /** Where the user read while the chat was drawn whole: a chat grown long under them opens
   * there, not at its end. */
  startAt: RefObject<ReadingPlace | null>;
  messages: TranscriptMessage[];
  /** One message, as the chat draws it. */
  draw: (message: TranscriptMessage, index: number) => ReactNode;
  header: ReactNode;
  footer: ReactNode;
  /** The user's message being edited, kept drawn so their draft stays. */
  editing: string | null;
}) {
  const [start] = useState(() => {
    const at = startAt.current;
    if (at?.kind !== "at") return null;
    const index = messages.findIndex((message) => message.id === at.id);
    return index === -1 ? null : { index, viewOffset: at.top };
  });
  // The chat scrolls itself on a wide window and the page on a narrow one.
  const { scroller, attach } = useScroller<HTMLDivElement>();
  const list = useRef<LegendListRef | null>(null);
  useNewQuestionAtEnd(messages, list);

  // Drawn however far the chat scrolls: a message the user pressed or typed in, so what they
  // began there (a card's field opened, words in it) stays; the one being edited; the newest,
  // whose finishing offers the file it made; and every message with a card still waiting, so the
  // voice and the lit card reach it as in a chat drawn whole.
  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set());
  const touch = (event: SyntheticEvent<HTMLDivElement>) => {
    const at = event.target instanceof Element ? event.target.closest("[data-message]") : null;
    const id = at instanceof HTMLElement ? at.dataset.message : undefined;
    if (id && !touched.has(id)) setTouched(new Set([...touched, id]));
  };
  const asking = useAskingCalls(sessionId);
  const waiting = messages.filter((message) => holdsWaitingCard(message, asking));
  const newest = messages.at(-1)?.id;
  const keep = [
    ...new Set([
      ...touched,
      ...(editing ? [editing] : []),
      ...(newest ? [newest] : []),
      ...waiting.map((message) => message.id),
    ]),
  ];
  const places = placesOf(messages, (message) => message.id);

  return (
    <div ref={attach} onClickCapture={touch} onInputCapture={touch}>
      <LegendList
        ref={list}
        data={messages}
        scrollElement={scroller}
        recycleItems={false}
        keyExtractor={(message) => message.id}
        getItemType={(message) => message.role}
        estimatedItemSize={ESTIMATE}
        drawDistance={SPARE_PX}
        initialScrollAtEnd={start === null}
        initialScrollIndex={start ?? undefined}
        maintainScrollAtEnd={FOLLOW}
        maintainScrollAtEndThreshold={AT_END}
        maintainVisibleContentPosition={{ data: true, size: true }}
        alwaysRender={{ keys: keep }}
        extraData={[draw, places]}
        ListHeaderComponent={<div className="flex flex-col items-center">{header}</div>}
        ListFooterComponent={
          // The empty first child takes the gap above whatever follows it, and none when nothing does.
          <div className="flex flex-col gap-3.5">
            <span />
            {footer}
          </div>
        }
        renderItem={({ item, index }) => (
          <div className="flex flex-col pt-3.5">
            <Placed at={places.get(item.id)} of={messages.length}>
              {draw(item, index)}
            </Placed>
          </div>
        )}
      />
    </div>
  );
}

/** A new question of the user's brings the chat to its end, wherever they had scrolled. */
function useNewQuestionAtEnd(messages: TranscriptMessage[], list: RefObject<LegendListRef | null>) {
  const lastQuestion = messages.filter((message) => message.role === "rep").at(-1)?.id;
  const asked = useRef(lastQuestion);
  useEffect(() => {
    if (lastQuestion === asked.current) return;
    asked.current = lastQuestion;
    void list.current?.scrollToEnd({ animated: false });
  }, [lastQuestion, list]);
}
