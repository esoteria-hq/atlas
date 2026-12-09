// The Atlas line that asks: pressed on a list page, it turns into the page's ask box in place.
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
  const { text, setText, asks, busy, ask, refusal, available, session } = usePageAsk(spec.page);
  const [open, setOpen] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const key = useRef<HTMLButtonElement>(null);
  const returning = useRef(false);
  const shown = open || text.trim() !== "";
  const example = useLineExample(spec);
  const chips = useSuggestedAsks(spec.page, { given: spec.asks, enabled: available && shown });
  useEffect(() => {
    if (shown) field.current?.focus({ preventScroll: true });
    else if (returning.current) {
      returning.current = false;
      key.current?.focus({ preventScroll: true });
    }
  }, [shown]);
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
        <Answers asks={asks} source={spec.source} session={session} title={spec.page.title} />
      </div>
    </div>
  );
}
