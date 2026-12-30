// What both page asks draw: the box, the suggestions, and the answers.
import { type FormEvent, type KeyboardEvent, type RefObject, useRef } from "react";
import type { Place } from "../../api/page-ask";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { CopyKey } from "../../components/copy-key";
import { Icon, type IconName } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { withoutMedia } from "../../components/media-lines";
import { type Sayable, SayingBars, useSaid } from "../../components/say";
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
  rolodex: { icon: "people", label: "People" },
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
    if (busy) {
      field.current?.focus();
      return;
    }
    onAsk();
  };
  return (
    <AskFrame
      onSubmit={submit}
      ring={ring}
      attach={
        <span aria-hidden="true" className="grid size-10 flex-none place-items-center text-ink-3">
          <Icon name="plus" size="s" />
        </span>
      }
    >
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

export interface PageAction {
  label: string;
  run: () => void;
  effect?: Sayable["effect"];
  doing?: string;
}

export function Suggestions({
  page,
  chips,
  actions = [],
  asks,
  disabled,
  onAsk,
}: {
  page: PageRef;
  chips: readonly AskChip[];
  actions?: readonly PageAction[];
  asks: readonly Ask[];
  disabled: boolean;
  onAsk: (question: string) => void;
}) {
  const asked = new Set(asks.map((one) => one.question.toLowerCase()));
  const actionNames = new Set(actions.map((a) => a.label.toLowerCase()));
  const left = chips
    .filter(
      (chip) => !asked.has(chip.ask.toLowerCase()) && !actionNames.has(chip.label.toLowerCase()),
    )
    .slice(0, Math.max(0, 3 - actions.length));
  const total = actions.length + left.length;
  const line = useRef<HTMLDivElement>(null);
  const fit = useMeasuredFitting(
    line,
    total,
    "[data-say-chip]",
    [...actions.map((a) => a.label), ...left.map((chip) => chip.label)].join("\n"),
  );
  const shownCount = Math.max(1, fit ?? total);
  const shownActions = actions.slice(0, shownCount);
  const shownChips = left.slice(0, Math.max(0, shownCount - shownActions.length));
  const pick = useSuggestionReports(page, fit === null ? [] : shownChips);
  const waiting = useSaid(
    disabled
      ? []
      : [
          ...shownActions.map((action) => ({
            words: action.label,
            run: action.run,
            effect: action.effect ?? ("goes" as const),
            doing: action.doing ?? action.label,
          })),
          ...shownChips.map((chip) => chipPhrase(chip, () => pick(chip, "voice", onAsk))),
        ],
  );
  if (waiting.length > 0) return <SayingBars waiting={waiting} />;
  if (total === 0) return null;
  const items: readonly {
    key: string;
    label: string;
    title: string;
    onClick: () => void;
  }[] = [
    ...actions.map((action) => ({
      key: `act:${action.label}`,
      label: action.label,
      title: action.label,
      onClick: action.run,
    })),
    ...left.map((chip) => ({
      key: chip.ask,
      label: chip.label,
      title: chip.ask,
      onClick: () => pick(chip, "click", onAsk),
    })),
  ];
  return (
    <div
      ref={line}
      role="group"
      aria-label="Things to say"
      className="relative flex flex-nowrap items-center gap-x-1 overflow-clip text-meta text-ink-3 [overflow-clip-margin:4px]"
    >
      <span className="mr-1 flex-none">Say</span>
      {items.map((item, i) => {
        const cut = i >= shownCount;
        return (
          <span
            key={item.key}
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
              title={item.title}
              disabled={disabled}
              onClick={item.onClick}
              className="min-w-0 truncate rounded-[6px] px-1 py-0.5 font-medium text-ink transition-colors hover:bg-paper disabled:text-ink-3"
            >
              “{item.label}”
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
    ...(chip.label.includes("…") ? { whole: chip.ask } : {}),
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
  title?: string | undefined;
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
      <div className="max-w-[80%] self-end rounded-[14px_14px_4px_14px] bg-bubble-user px-3.5 py-[9px] text-body leading-[1.45] whitespace-pre-wrap text-bubble-user-ink shadow-[inset_0_0_0_1px_var(--color-bubble-user-edge)] [overflow-wrap:anywhere] selection:bg-bubble-user-ink selection:text-bubble-user">
        {ask.question}
      </div>
      <div className="flex min-w-0 flex-col gap-2">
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
              <CopyKey text={ask.answer} rich />
            </div>
          </>
        )}
      </div>
    </div>
  );
}
