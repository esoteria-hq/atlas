// The Atlas line that asks (old Atlas apps/desktop/src/renderer/paper/line-ask.tsx; old Atlas
// ADR-2002): on a list page, pressing the line turns it into the page's ask box in the same place,
// with the suggestions under it and the answers under those. Leaving the box empty, or Escape,
// turns it back into the line; the answers stay. Where nothing answers about a page yet, it is
// the plain line. Words said over the window that are no phrase and no card word are asked here,
// opening the box, as if typed (store/conversation.ts). The line offers one sentence at its right
// end in either case (N1, use-line-example.ts): the page's first suggestion from Atlas, else its
// fixed sentence; said or clicked, it starts a new chat. While a card on the page is lit, its words
// are the screen's one invitation, so the line offers none (P10).
import {
  type FocusEvent,
  type KeyboardEvent,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import { AtlasLine, type LineAct } from "../../components/page";
import { useConversationTarget } from "../../store/conversation";
import { Answers, PageAskBox, Suggestions } from "./PageAnswers";
import type { PageAskSpec } from "./page-asks";
import { usePageAsk } from "./use-page-ask";
import { useLineExample } from "./use-line-example";
import { useSuggestedAsks } from "./use-suggested-asks";

export function LineAsk({
  text: line,
  acts = [],
  spec,
}: {
  text: ReactNode;
  acts?: readonly LineAct[];
  spec: PageAskSpec;
}) {
  const { text, setText, asks, busy, ask, refusal, available } = usePageAsk(spec.page);
  const [open, setOpen] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const key = useRef<HTMLButtonElement>(null);
  const returning = useRef(false);
  const shown = open || text.trim() !== "";
  const example = useLineExample(spec);
  // Asked only once the box opens: closed, the line shows no suggestions. Their group stays
  // mounted either way, so opening the box again in the same visit reports nothing new.
  const chips = useSuggestedAsks(spec.page, { given: spec.asks, enabled: available && shown });
  useEffect(() => {
    if (shown) field.current?.focus({ preventScroll: true });
    else if (returning.current) {
      returning.current = false;
      key.current?.focus({ preventScroll: true });
    }
  }, [shown]);
  // Said over the window, words that are no phrase and no card word are asked here, as if typed,
  // unless it can't ask now.
  useConversationTarget(available ? "page" : null, (words, onScreen) => {
    if (refusal) return { refused: refusal };
    setOpen(true);
    ask(words, onScreen);
    return true;
  });
  if (!available) return <AtlasLine text={line} acts={acts} example={example} />;

  const onBlur = (event: FocusEvent<HTMLDivElement>) => {
    if (event.currentTarget.contains(event.relatedTarget)) return;
    if (!text.trim() && !busy) setOpen(false);
  };
  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    setText("");
    returning.current = true;
    setOpen(false);
  };

  return (
    <div className="flex flex-col gap-2.5" onBlur={onBlur}>
      {shown ? (
        <PageAskBox
          spec={spec}
          field={field}
          text={text}
          busy={busy}
          onText={setText}
          onAsk={() => {
            setOpen(true);
            ask(text);
          }}
          onKeyDown={onKey}
        />
      ) : (
        <AtlasLine
          text={line}
          acts={acts}
          ask={{ cue: spec.cue, seen: spec.seen, run: () => setOpen(true) }}
          askKey={key}
          example={example}
        />
      )}
      <Suggestions page={spec.page} chips={chips} asks={asks} disabled={busy} onAsk={ask} />
      <div className="mt-0.5">
        <Answers asks={asks} source={spec.source} />
      </div>
    </div>
  );
}
