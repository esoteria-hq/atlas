// A long chat's messages, drawn only in view and a few spare (Legend List).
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

const FOLLOW = {
  animated: false,
  on: { dataChange: true, itemLayout: true, footerLayout: true, layout: true },
} as const satisfies MaintainScrollAtEndOptions;

/** How near its end a chat may be scrolled, as a share of what it shows, and be at its end. */
export const AT_END = 0.2;

export const showsEnd = (scroller: HTMLElement) =>
  scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <=
  AT_END * scroller.clientHeight;

/** `top`: px below the top of what the user sees, above it when negative. */
export type ReadingPlace = { kind: "end" } | { kind: "at"; id: string; top: number };

export function LongChat({
  sessionId,
  startAt,
  listRef,
  messages,
  draw,
  header,
  footer,
  editing,
}: {
  sessionId: string | null;
  startAt: RefObject<ReadingPlace | null>;
  listRef?: RefObject<LegendListRef | null>;
  messages: TranscriptMessage[];
  draw: (message: TranscriptMessage, index: number) => ReactNode;
  header: ReactNode;
  footer: ReactNode;
  editing: string | null;
}) {
  const [start] = useState(() => {
    const at = startAt.current;
    if (at?.kind !== "at") return null;
    const index = messages.findIndex((message) => message.id === at.id);
    return index === -1 ? null : { index, viewOffset: at.top };
  });
  const { scroller, attach } = useScroller<HTMLDivElement>();
  const ownList = useRef<LegendListRef | null>(null);
  const list = listRef ?? ownList;
  useNewQuestionAtEnd(messages, list);

  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set());
  const touch = (event: SyntheticEvent<HTMLDivElement>) => {
    const at = event.target instanceof Element ? event.target.closest("[data-message]") : null;
    const id = at instanceof HTMLElement ? at.dataset.message : undefined;
    if (id && !touched.has(id)) setTouched(new Set([...touched, id]));
  };
  const asking = useAskingCalls(sessionId);
  const keep = alwaysDrawn({
    messages,
    touched,
    editing,
    waits: (message) => holdsWaitingCard(message, asking),
  });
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
        {...(start !== null ? { initialScrollIndex: start } : {})}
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
          <div className="flex flex-col gap-3.5 pt-3.5">
            <Placed at={places.get(item.id)} of={messages.length}>
              {draw(item, index)}
            </Placed>
          </div>
        )}
      />
    </div>
  );
}

/** The messages drawn however far the chat scrolls: one the user pressed or typed in (what they
 * began there stays), the one being edited, the newest, and every one with a card still waiting
 * (the voice and the lit card reach it). */
function alwaysDrawn({
  messages,
  touched,
  editing,
  waits,
}: {
  messages: readonly TranscriptMessage[];
  touched: ReadonlySet<string>;
  editing: string | null;
  waits: (message: TranscriptMessage) => boolean;
}): string[] {
  const newest = messages.at(-1)?.id;
  return [
    ...new Set([
      ...touched,
      ...(editing ? [editing] : []),
      ...(newest ? [newest] : []),
      ...messages.filter(waits).map((message) => message.id),
    ]),
  ];
}

function useNewQuestionAtEnd(messages: TranscriptMessage[], list: RefObject<LegendListRef | null>) {
  const lastQuestion = messages.filter((message) => message.role === "rep").at(-1)?.id;
  const asked = useRef(lastQuestion);
  useEffect(() => {
    if (lastQuestion === asked.current) return;
    asked.current = lastQuestion;
    void list.current?.scrollToEnd({ animated: false });
  }, [lastQuestion, list]);
}
