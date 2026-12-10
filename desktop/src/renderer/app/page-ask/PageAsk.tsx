// The foot box: at the end of a page that is one thing, a box that asks about what it shows.
// Key it by what the page shows, so another page starts afresh.
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { OnScreen } from "../../../contract/generated";
import { useModelOff } from "../../api/health";
import { useToastFloor } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { useConversationTarget } from "../../store/conversation";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores } from "../session";
import { Answers, type PageAction, PageAskBox, Suggestions } from "./PageAnswers";
import type { PageAskSpec } from "./page-asks";
import { usePageAsk } from "./use-page-ask";
import { useSuggestedAsks } from "./use-suggested-asks";

type Asking = ReturnType<typeof usePageAsk>;
type Take = (words: string) => Promise<boolean> | null;

const KEEP = "ml-[var(--ask-left,0px)] max-w-[var(--ask-width,none)]";

export function PageAsk({
  spec,
  column,
  field: given,
  take,
  conversation,
  kept,
  asking,
  keep,
  actions = [],
  chatFallback = false,
}: {
  keep?: string;
  spec: PageAskSpec;
  column?: string;
  field?: RefObject<HTMLTextAreaElement | null>;
  take?: Take;
  conversation?: { key: string; host: HTMLElement | null; onAsked: () => void };
  kept?: string;
  asking?: Asking;
  actions?: readonly PageAction[];
  /** When `page.ask` is unavailable, still show the bottom dock and start a chat instead. */
  chatFallback?: boolean;
}) {
  const own = usePageAsk(spec.page, asking ? undefined : (conversation?.key ?? kept), keep);
  const page = asking ?? own;
  const { chat } = useChatStores();
  const navigator = useNavigator();
  const [fallbackText, setFallbackText] = useState("");
  const ownField = useRef<HTMLTextAreaElement>(null);
  const dock = useRef<HTMLDivElement>(null);
  const answers = useRef<HTMLDivElement>(null);
  const newest = page.asks.at(-1);
  useFollowNewest(
    answers,
    dock,
    `${page.asks.length}:${newest?.answer !== null || !!newest?.failed}`,
  );
  useKeepToColumn(dock, column);
  const asked = (words: string, onScreen?: OnScreen) => {
    if (!page.available) {
      const trimmed = words.trim();
      if (trimmed) void startSession(chat, navigator, trimmed);
      return;
    }
    page.ask(words, onScreen);
    conversation?.onAsked();
  };
  useWordsSaidHere(page, take, asked);
  if (!page.available && !chatFallback) return null;

  const dockText = page.available ? page.text : fallbackText;
  const setDockText = page.available ? page.setText : setFallbackText;
  const said = (
    <>
      <Answers
        asks={page.asks}
        source={spec.source}
        session={page.session}
        title={spec.page.title}
      />
    </>
  );
  return (
    <>
      {page.available &&
        (conversation ? (
          conversation.host &&
          createPortal(
            page.asks.length === 0 && !page.opening && !page.openFailed ? null : said,
            conversation.host,
          )
        ) : (
          <div ref={answers} className={KEEP}>
            {said}
          </div>
        ))}
      <AskDock
        dock={dock}
        spec={spec}
        page={page}
        text={dockText}
        onText={setDockText}
        field={given ?? ownField}
        meeting={!!conversation}
        actions={actions}
        asked={asked}
        onAsk={() => {
          const trimmed = dockText.trim();
          const taken = take?.(trimmed);
          if (taken) void taken.then((done) => done && setDockText(""));
          else {
            if (!page.available) setFallbackText("");
            asked(dockText);
          }
        }}
      />
    </>
  );
}

function useWordsSaidHere(
  page: Asking,
  take: Take | undefined,
  asked: (words: string, onScreen?: OnScreen) => void,
) {
  useConversationTarget(page.available ? "page" : null, (words, onScreen) => {
    if (take?.(words)) return true;
    if (page.refusal) return { refused: page.refusal };
    asked(words, onScreen);
    return true;
  });
}

function AskDock({
  dock,
  spec,
  page,
  text,
  onText,
  field,
  meeting,
  actions,
  asked,
  onAsk,
}: {
  dock: RefObject<HTMLDivElement | null>;
  spec: PageAskSpec;
  page: Asking;
  text: string;
  onText: (text: string) => void;
  field: RefObject<HTMLTextAreaElement | null>;
  meeting: boolean;
  actions: readonly PageAction[];
  asked: (words: string) => void;
  onAsk: () => void;
}) {
  const modelOff = useModelOff();
  const suggested = useSuggestedAsks(spec.page, {
    ...(spec.asks !== undefined ? { given: spec.asks } : {}),
    enabled: !modelOff,
  });
  const example = spec.example;
  const fallback: readonly PageAction[] =
    !modelOff && suggested.length === 0 && actions.length === 0 && example
      ? [
          {
            label: example,
            run: () => asked(example),
            doing: `Asking “${example}”`,
          },
        ]
      : [];
  const shownActions = actions.length > 0 ? actions : fallback;
  useToastFloor(dock);
  return (
    <div
      ref={dock}
      className="sticky bottom-0 z-[4] -mx-2 mt-auto flex w-[calc(100%+1rem)] flex-col gap-2 bg-paper-2 px-2 pt-3 pb-[18px] before:pointer-events-none before:absolute before:inset-x-0 before:-top-8 before:h-8 before:bg-gradient-to-t before:from-paper-2 before:to-transparent"
    >
      {page.openFailed && (
        <p role="alert" className={`${KEEP} m-0 flex items-center gap-2 text-faint text-ink-2`}>
          {meeting
            ? "Couldn't open this meeting's chat."
            : "Couldn't open what you asked here before."}
          <Button variant="ghost" size="sm" onClick={page.reopen}>
            Try again
          </Button>
        </p>
      )}
      <div className={KEEP}>
        <Suggestions
          page={spec.page}
          chips={suggested}
          actions={shownActions}
          asks={page.asks}
          disabled={page.busy}
          onAsk={asked}
        />
      </div>
      <div className={KEEP}>
        <PageAskBox
          spec={spec}
          field={field}
          text={text}
          busy={page.busy}
          ring
          onText={onText}
          onAsk={onAsk}
        />
      </div>
    </div>
  );
}

function useFollowNewest(
  answers: RefObject<HTMLDivElement | null>,
  dock: RefObject<HTMLDivElement | null>,
  moment: string,
) {
  useEffect(() => {
    const newest = answers.current?.querySelector("section")?.lastElementChild;
    if (!(newest instanceof HTMLElement)) return;
    newest.style.scrollMarginBottom = `${(dock.current?.offsetHeight ?? 0) + 16}px`;
    newest.scrollIntoView({ block: "end" });
  }, [answers, dock, moment]);
}

function useKeepToColumn(dock: RefObject<HTMLDivElement | null>, column: string | undefined) {
  useLayoutEffect(() => {
    const foot = dock.current;
    const page = foot?.parentElement;
    const words = column ? page?.querySelector(column) : null;
    if (!foot || !page || !words) return;
    const place = () => {
      const span = foot.getBoundingClientRect();
      const inset = parseFloat(getComputedStyle(foot).paddingLeft) || 0;
      const keep = words.getBoundingClientRect();
      page.style.setProperty("--ask-left", `${keep.left - span.left - inset}px`);
      page.style.setProperty("--ask-width", `${keep.width}px`);
    };
    place();
    const sized = new ResizeObserver(place);
    sized.observe(words);
    sized.observe(foot);
    return () => {
      sized.disconnect();
      page.style.removeProperty("--ask-left");
      page.style.removeProperty("--ask-width");
    };
  }, [dock, column]);
}
