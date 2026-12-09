// What both page asks draw: the box, the suggestions, and the answers.
import { type FormEvent, type KeyboardEvent, type RefObject, useRef } from "react";
import type { Place } from "../../api/page-ask";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { CopyKey } from "../../components/copy-key";
import { Icon, type IconName } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { withoutMedia } from "../../components/media-lines";
import { Orb } from "../../components/orb/Orb";
import { type Sayable, useSaid } from "../../components/say";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores } from "../session";
import type { AskChip, PageRef } from "../../api/page-ask";
import type { PageAskSpec } from "./page-asks";
import type { Ask } from "./use-page-ask";
import { useSuggestionReports } from "../../api/suggestion-reports";
import { useMeasuredFitting } from "../../lib/use-fitting";
import { cn } from "../../lib/utils";

const PLACES: Record<Place, { icon: IconName; label: string }> = {
  mail: { icon: "mail", label: "Your mail" },
  calendar: { icon: "cal", label: "Your calendar" },
  meetings: { icon: "headset", label: "Your meetings" },
  rolodex: { icon: "people", label: "Your Rolodex" },
  memory: { icon: "book", label: "Memory" },
  files: { icon: "file", label: "Your files" },
  messages: { icon: "chat", label: "Your messages" },
  web: { icon: "globe", label: "The web" },
};

export function PageAskBox({
  spec,
  field,
  text,
  busy,
  ring = false,
  onText,
  onAsk,
  onKeyDown,
}: {
  spec: PageAskSpec;
  field: RefObject<HTMLTextAreaElement | null>;
  text: string;
  busy: boolean;
  ring?: boolean;
  onText: (text: string) => void;
  onAsk: () => void;
  onKeyDown?: (event: KeyboardEvent<HTMLTextAreaElement>) => void;
}) {
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (busy) field.current?.focus();
    onAsk();
  };
  return (
    <AskFrame onSubmit={submit} orb ring={ring}>
      <PromptField
        ref={field}
        aria-label={spec.placeholder}
        placeholder={spec.placeholder}
        value={text}
        onChange={(event) => onText(event.target.value)}
        onKeyDown={onKeyDown}
        className="flex-1 py-2 text-base leading-6"
      />
      <AskSend ready={!busy && text.trim().length > 0} label="Ask Atlas" />
    </AskFrame>
  );
}

export function Suggestions({
  page,
  chips,
  asks,
  disabled,
  onAsk,
}: {
  page: PageRef;
  chips: readonly AskChip[];
  asks: readonly Ask[];
  disabled: boolean;
  onAsk: (question: string) => void;
}) {
  const asked = new Set(asks.map((one) => one.question.toLowerCase()));
  const left = chips.filter((chip) => !asked.has(chip.ask.toLowerCase())).slice(0, 3);
  const line = useRef<HTMLDivElement>(null);
  const fit = useMeasuredFitting(
    line,
    left.length,
    "[data-say-chip]",
    left.map((chip) => chip.label).join("\n"),
  );
  const shown = left.slice(0, Math.max(1, fit ?? left.length));
  const pick = useSuggestionReports(page, fit === null ? [] : shown);
  useSaid(disabled ? [] : shown.map((chip) => chipPhrase(chip, () => pick(chip, "voice", onAsk))));
  if (left.length === 0) return null;
  return (
    <div
      ref={line}
      role="group"
      aria-label="Things to say"
      className="relative flex flex-nowrap items-center gap-x-1 overflow-clip text-meta text-ink-3 [overflow-clip-margin:4px]"
    >
      <span className="mr-1 flex-none">Say</span>
      {left.map((chip, i) => {
        const cut = i >= shown.length;
        return (
          <span
            key={chip.ask}
            data-say-chip=""
            aria-hidden={cut || undefined}
            inert={cut}
            className={cn(
              "inline-flex min-w-0 flex-none items-center gap-1",
              i === 0 && "max-w-[calc(100%-2.5rem)]",
              cut && "invisible",
            )}
          >
            {i > 0 && <span aria-hidden="true">·</span>}
            <button
              data-raw="word"
              type="button"
              title={chip.ask}
              disabled={disabled}
              onClick={() => pick(chip, "click", onAsk)}
              className="min-w-0 truncate rounded-[6px] px-1 py-0.5 font-medium text-ink transition-colors hover:bg-paper disabled:text-ink-3"
            >
              “{chip.label}”
            </button>
          </span>
        );
      })}
    </div>
  );
}

export function chipPhrase(chip: AskChip, onAsk: (question: string) => void): Sayable {
  return {
    words: chip.label,
    whole: chip.label.includes("…") ? chip.ask : undefined,
    run: () => onAsk(chip.ask),
    effect: "goes",
    doing: `Asking “${chip.label}”`,
  };
}

export function Answers({
  asks,
  source,
  session = null,
  title,
}: {
  asks: readonly Ask[];
  source: PageAskSpec["source"];
  session?: string | null;
  title?: string;
}) {
  const newest = asks.at(-1);
  return (
    <>
      {asks.length > 0 && (
        <section aria-label="Answers on this page" className="flex w-full flex-col gap-[18px]">
          {asks.map((one) => (
            <Answer key={one.id} ask={one} source={source} session={session} title={title} />
          ))}
        </section>
      )}
      <output className="sr-only" aria-live="polite">
        {newest?.answer ?? ""}
      </output>
    </>
  );
}

function Answer({
  ask,
  source,
  session,
  title,
}: {
  ask: Ask;
  source: PageAskSpec["source"];
  session: string | null;
  title?: string;
}) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  const continueInChat = () => {
    const target = ask.session ?? session;
    if (target) {
      if (chat.$chat.get().connection !== "open") {
        toast(
          "Atlas hasn't answered yet, so it can't open this chat yet. Try again when it's back.",
        );
        return;
      }
      if (chat.$chat.get().sessionId === target) chat.reload(target);
      navigator.go("session", { id: target });
      if (title) navigator.remember({ title });
      return;
    }
    startSession(chat, navigator, ask.question);
  };
  return (
    <div className="flex flex-col gap-3">
      <div className="max-w-[80%] self-end rounded-[14px_14px_4px_14px] bg-ink px-3.5 py-[9px] text-body leading-[1.45] whitespace-pre-wrap text-paper-2 [overflow-wrap:anywhere] selection:bg-paper-2 selection:text-ink">
        {ask.question}
      </div>
      <div className="grid grid-cols-[30px_minmax(0,1fr)] items-start gap-3">
        <Orb size={30} />
        <div className="flex min-w-0 flex-col gap-2 pt-1">
          {ask.failed ? (
            <p className="m-0 text-body text-ink-2">{ask.failed}</p>
          ) : ask.answer === null ? (
            <p className="working m-0 text-[0.875rem] leading-normal">Atlas is reading this page</p>
          ) : (
            <>
              <Markdown text={withoutMedia(ask.answer)} />
              <ul aria-label="Where Atlas looked" className="m-0 flex list-none gap-1.5 p-0">
                {[source, ...ask.looked.map((place) => PLACES[place])].map(({ icon, label }) => (
                  <li
                    key={label}
                    title={label}
                    className="grid size-[30px] place-items-center rounded-[10px] bg-paper-3 text-ink-2"
                  >
                    <Icon name={icon} size="s" />
                    <span className="sr-only">{label}</span>
                  </li>
                ))}
              </ul>
              <div className="-ml-2 flex items-center gap-0.5">
                <Button variant="ghost" size="sm" onClick={continueInChat}>
                  <Icon name="chat" size="xs" />
                  Continue in a chat
                </Button>
                <CopyKey text={ask.answer} />
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
