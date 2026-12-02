// The foot box (old Atlas apps/desktop/src/renderer/paper/page-ask.tsx; old Atlas ADR-2002,
// ADR-2009): at the end of a page that is one thing (a document, a meeting, a person), a box that
// asks about what the page shows. The answers land after the page's content; the box stays pinned
// at the foot with the page's suggestions above it. On a page with a reading column, both keep to
// that column's edges. Words that are the page's own job (a reminder on a person) go to the page
// instead of being asked. A page with a conversation of its own (a meeting's Chat tab) has Atlas
// keep it, draws it in its place, and opens that place on asking; a page whose conversation Atlas
// keeps without a place of its own (a person, a document) draws it after the page's content. Key
// it by what the page shows, so another page starts afresh. Words said over the window that are no
// phrase and no card word are asked here, as if typed (store/conversation.ts), unless it can't ask
// now. A routine Atlas saved or changed answering here shows as its Routine card under the answers.
import { type RefObject, useEffect, useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import type { OnScreen } from "../../../contract/generated";
import { useToastFloor } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { useConversationTarget } from "../../store/conversation";
import { Answers, PageAskBox, Suggestions } from "./PageAnswers";
import type { PageAskSpec } from "./page-asks";
import { usePageAsk } from "./use-page-ask";
import { useSuggestedAsks } from "./use-suggested-asks";

type Asking = ReturnType<typeof usePageAsk>;
/** The page's own job for these words, when they are one: true once done. Null: a question. */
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
}: {
  /** The key this box's unsent words are kept under while the user is away (R139). */
  keep?: string;
  spec: PageAskSpec;
  /** A selector for the page's reading column, whose edges the answers and the box keep to. */
  column?: string;
  /** The box, for the page to focus (its Atlas line is a key to it). */
  field?: RefObject<HTMLTextAreaElement | null>;
  /** The page's own job for these words, when they are one: true once done, which clears the
   * box. Null: they are a question. */
  take?: Take;
  /** The page's own conversation: the key Atlas keeps it under, where it is drawn instead of
   * after the page's content, and what opens that place once a question is asked. */
  conversation?: { key: string; host: HTMLElement | null; onAsked: () => void };
  /** The key Atlas keeps the page's conversation under, on a page with no place of its own for
   * it: what was asked before opens after the page's content. */
  kept?: string;
  /** The page's asks, when something else on the page asks too (a Memory section's own box). */
  asking?: Asking;
}) {
  // Given the page's asks, this box keeps no conversation of its own.
  const own = usePageAsk(spec.page, asking ? undefined : (conversation?.key ?? kept), keep);
  const page = asking ?? own;
  const ownField = useRef<HTMLTextAreaElement>(null);
  const dock = useRef<HTMLDivElement>(null);
  const answers = useRef<HTMLDivElement>(null);
  const newest = page.asks.at(-1);
  // Follow the newest question, and again once its answer lands.
  useFollowNewest(
    answers,
    dock,
    `${page.asks.length}:${newest?.answer !== null || !!newest?.failed}`,
  );
  useKeepToColumn(dock, column);
  const asked = (words: string, onScreen?: OnScreen) => {
    page.ask(words, onScreen);
    conversation?.onAsked();
  };
  useWordsSaidHere(page, take, asked);
  if (!page.available) return null;

  const said = (
    <>
      <Answers asks={page.asks} source={spec.source} />
    </>
  );
  return (
    <>
      {conversation ? (
        conversation.host &&
        createPortal(
          // R98: nothing printed before the first ask: the ask box says where to ask.
          page.asks.length === 0 && !page.opening && !page.openFailed ? null : said,
          conversation.host,
        )
      ) : (
        <div ref={answers} className={KEEP}>
          {said}
        </div>
      )}
      <AskDock
        dock={dock}
        spec={spec}
        page={page}
        field={given ?? ownField}
        meeting={!!conversation}
        asked={asked}
        onAsk={() => {
          const taken = take?.(page.text.trim());
          if (taken) void taken.then((done) => done && page.setText(""));
          else asked(page.text);
        }}
      />
    </>
  );
}

/** Words said over the window that are no phrase and no card word, taken here: the page's own job
 * when they are one, else asked as if typed, or refused while it can't ask. */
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

/** The foot, pinned: what was asked here before failing to open, the suggestions, and the box.
 * While what was asked before opens it draws no line of its own (the box waits): the page copy
 * opens it at once on every visit but the first. */
function AskDock({
  dock,
  spec,
  page,
  field,
  meeting,
  asked,
  onAsk,
}: {
  dock: RefObject<HTMLDivElement | null>;
  spec: PageAskSpec;
  page: Asking;
  field: RefObject<HTMLTextAreaElement | null>;
  /** The page's conversation is a meeting's chat. */
  meeting: boolean;
  asked: (words: string) => void;
  onAsk: () => void;
}) {
  const chips = useSuggestedAsks(spec.page, { given: spec.asks });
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
          chips={chips}
          asks={page.asks}
          disabled={page.busy}
          onAsk={asked}
        />
      </div>
      <div className={KEEP}>
        <PageAskBox
          spec={spec}
          field={field}
          text={page.text}
          busy={page.busy}
          ring
          onText={page.setText}
          onAsk={onAsk}
        />
      </div>
    </div>
  );
}

/** Bring the newest ask into view above the pinned box whenever `moment` changes. */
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

/** Measures the reading column against the page's into --ask-left and --ask-width on the page, so
 * the answers and the box end where the words end. The dock's paper still spans the page. */
function useKeepToColumn(dock: RefObject<HTMLDivElement | null>, column: string | undefined) {
  useLayoutEffect(() => {
    const foot = dock.current;
    const page = foot?.parentElement;
    const words = column ? page?.querySelector(column) : null;
    if (!foot || !page || !words) return;
    const place = () => {
      // From the dock's content edge: its own side padding is already between them.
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
