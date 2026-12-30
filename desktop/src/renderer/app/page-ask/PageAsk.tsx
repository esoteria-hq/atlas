// The page's box: it asks about what the page shows. Atlas is up in the sky over the page with a
// thing or two to say beside them, and the box unfolds round them, its answers under it.
// Key it by what the page shows, so another page starts afresh.
import { type RefObject, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Hearing } from "../../../preload/bridge";
import type { OnScreen } from "../../../contract/generated";
import type { AskChip } from "../../api/page-ask";
import { Reported } from "../../api/suggestion-reports";
import { useModelOff } from "../../api/health";
import { AskFloat } from "../../components/ask-float";
import { Button } from "../../components/ui/button";
import { $boxOpen } from "../../store/atlas-box";
import { useConversationTarget } from "../../store/conversation";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores } from "../session";
import { Answers, type PageAction, PageAskBox, Suggestions } from "./PageAnswers";
import type { PageAskSpec } from "./page-asks";
import { usePageAsk, useKeptAsk } from "./use-page-ask";
import { useSuggestedAsks } from "./use-suggested-asks";

type Asking = ReturnType<typeof usePageAsk>;
type Take = (words: string) => Promise<boolean> | null;

export function PageAsk({
  spec,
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
  field?: RefObject<HTMLTextAreaElement | null>;
  take?: Take;
  conversation?: { key: string; host: HTMLElement | null; onAsked: () => void };
  kept?: string;
  asking?: Asking;
  actions?: readonly PageAction[];
  /** When `page.ask` is unavailable, still offer the box, and start a chat instead. */
  chatFallback?: boolean;
}) {
  // Words left in the box are there when the user comes back to the page.
  const held = keep ?? `ask:${spec.page.kind}:${spec.page.subject?.id ?? ""}`;
  const own = usePageAsk(spec.page, asking ? undefined : (conversation?.key ?? kept), held);
  const page = asking ?? own;
  const { chat } = useChatStores();
  const navigator = useNavigator();
  const [fallbackText, setFallbackText] = useKeptAsk(`${held}:chat`);
  const ownField = useRef<HTMLTextAreaElement>(null);
  const answers = useRef<HTMLDivElement>(null);
  // Read and reported here, once a visit: what shows them goes from beside the sun to under the box
  // and back each time it is opened.
  const modelOff = useModelOff();
  const suggested = useSuggestedAsks(spec.page, {
    ...(spec.asks !== undefined ? { given: spec.asks } : {}),
    enabled: !modelOff && (page.available || chatFallback),
  });
  const [reported] = useState(() => new Reported());
  const newest = page.asks.at(-1);
  useFollowNewest(answers, `${page.asks.length}:${newest?.answer !== null || !!newest?.failed}`);
  const asked = (words: string, onScreen?: OnScreen, follow?: Hearing["follow"]) => {
    if (!page.available) {
      const trimmed = words.trim();
      if (trimmed) void startSession(chat, navigator, trimmed);
      return;
    }
    page.ask(words, onScreen, follow);
    // Its answer comes under the box, or in the meeting's own chat.
    $boxOpen.set(!conversation);
    // A suggestion pressed goes as it is asked; the cursor it had is the box's, not the page's.
    if (!conversation) (given ?? ownField).current?.focus({ preventScroll: true });
    conversation?.onAsked();
  };
  useWordsSaidHere(page, take, asked);
  if (!page.available && !chatFallback) return null;

  const dockText = page.available ? page.text : fallbackText;
  const setDockText = page.available ? page.setText : setFallbackText;
  const said = (
    <Answers asks={page.asks} source={spec.source} session={page.session} title={spec.page.title} />
  );
  const waits = page.asks.length > 0 || page.opening || page.openFailed;
  const failed = page.openFailed && (
    <p role="alert" className="m-0 flex items-center gap-2 px-3 pt-2 text-faint text-ink-2">
      {conversation
        ? "Couldn't open this meeting's chat."
        : "Couldn't open what you asked here before."}
      <Button variant="ghost" size="sm" onClick={page.reopen}>
        Try again
      </Button>
    </p>
  );
  return (
    <>
      {page.available &&
        conversation?.host &&
        createPortal(
          waits ? (
            <>
              {failed}
              {said}
            </>
          ) : null,
          conversation.host,
        )}
      <AskFloat
        drafted={dockText.trim().length > 0}
        says={
          <Says
            spec={spec}
            suggested={suggested}
            reported={reported}
            modelOff={modelOff}
            page={page}
            actions={actions}
            asked={asked}
          />
        }
        answers={
          page.available && !conversation && waits ? <div ref={answers}>{said}</div> : undefined
        }
      >
        {!conversation && failed}
        <PageAskBox
          spec={spec}
          field={given ?? ownField}
          text={dockText}
          busy={page.busy}
          ring
          onText={setDockText}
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
      </AskFloat>
    </>
  );
}

function useWordsSaidHere(page: Asking, take: Take | undefined, asked: Asking["ask"]) {
  useConversationTarget(page.available ? "page" : null, (words, onScreen, follow) => {
    if (take?.(words)) return true;
    if (page.refusal) return { refused: page.refusal };
    asked(words, onScreen, follow);
    return true;
  });
}

/** What may be said to Atlas here: the page's own acts first, then what they would suggest. */
function Says({
  spec,
  suggested,
  reported,
  modelOff,
  page,
  actions,
  asked,
}: {
  spec: PageAskSpec;
  suggested: readonly AskChip[];
  reported: Reported;
  modelOff: boolean;
  page: Asking;
  actions: readonly PageAction[];
  asked: (words: string) => void;
}) {
  const example = spec.example;
  const fallback: readonly PageAction[] =
    !modelOff && suggested.length === 0 && actions.length === 0 && example
      ? [{ label: example, run: () => asked(example), doing: `Asking “${example}”` }]
      : [];
  return (
    <Suggestions
      page={spec.page}
      chips={suggested}
      actions={actions.length > 0 ? actions : fallback}
      asks={page.asks}
      disabled={page.busy}
      reported={reported}
      onAsk={asked}
    />
  );
}

/** The newest answer is the one in view. */
function useFollowNewest(answers: RefObject<HTMLDivElement | null>, moment: string) {
  useEffect(() => {
    const newest = answers.current?.querySelector("section")?.lastElementChild;
    if (newest instanceof HTMLElement) newest.scrollIntoView({ block: "nearest" });
  }, [answers, moment]);
}
