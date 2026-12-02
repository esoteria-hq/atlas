// The email a reply card answers, and the thread it's in, read right in the card: who wrote, when
// and their opening words; the thread oldest first, each message one line until opened, the one
// the reply answers open; and each message whole as its sender made it (`approval.original`). A
// message runs sealed with nothing of it running, its pictures from the web blank until the rep
// asks (loading one can tell the sender it was opened), its links opening in the rep's browser,
// and the earlier mail it quotes folded away until asked.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { EmailReplyingTo, ThreadMessage } from "../../../contract/generated";
import { type EngineClient, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { cn } from "../../lib/utils";
import { whenOf } from "../../lib/time";

/** Who sent the email a reply answers, when, and its opening words; under them, that email whole,
 * or the whole thread when there's more to it. A follow-up on the user's own email (a nudge on a
 * quote nobody answered) says so, never that it replies to their own address. */
export function ReplyingTo({ cardId, answered }: { cardId: string; answered: EmailReplyingTo }) {
  const [open, setOpen] = useState(false);
  const many = (answered.messages ?? 1) > 1;
  const whose = answered.mine ? "your" : "their";
  const engine = useEngine();
  const queries = useQueryClient();
  // Read as the pointer or the keyboard comes to Show, so it opens at once: never kept on this
  // computer, as no email is (docs/adr/2026-10-24-the-desktop-keeps-a-page-copy.md).
  const readAhead = () => {
    if (many) void queries.prefetchQuery(threadQuery(engine, cardId));
    else void queries.prefetchQuery(originalQuery(engine, cardId, null, false, false));
  };
  return (
    <section
      aria-label={answered.mine ? "Following up on" : "Replying to"}
      className="flex flex-col gap-1.5 rounded-inset bg-paper px-3 py-2 text-meta"
    >
      <p className="m-0 flex flex-wrap items-baseline gap-x-1.5 text-ink-3">
        {answered.mine ? (
          <span>Following up on your email</span>
        ) : (
          <>
            <span>Replying to</span>{" "}
            <b className="font-medium text-ink-2 [overflow-wrap:anywhere]">{answered.sender}</b>
          </>
        )}
        {answered.date && (
          <>
            {" "}
            <span>· {whenSent(answered.date)}</span>
          </>
        )}
      </p>
      {open ? (
        many ? (
          <Thread cardId={cardId} />
        ) : (
          <WholeEmail cardId={cardId} messageId={null} title={answered.subject} whose={whose} />
        )
      ) : (
        answered.preview && (
          <p className="m-0 line-clamp-2 text-ink-3 [overflow-wrap:anywhere]">{answered.preview}</p>
        )
      )}
      <TextButton expanded={open} onClick={() => setOpen(!open)} onAhead={readAhead}>
        {open
          ? many
            ? "Hide the thread"
            : `Hide ${whose} email`
          : many
            ? `Show the thread · ${answered.messages ?? 1} emails`
            : `Show ${whose} email`}
      </TextButton>
    </section>
  );
}

const threadQuery = (engine: EngineClient, cardId: string) => ({
  queryKey: ["email-thread", cardId],
  queryFn: () => engine.request("approval.thread", { approval_id: cardId }),
  staleTime: Infinity,
  retry: false,
});

/** A message of the thread whole, as Atlas reads it; the address main serves it at is read apart,
 * each time it shows. */
const originalQuery = (
  engine: EngineClient,
  cardId: string,
  messageId: string | null,
  pictures: boolean,
  quoted: boolean,
) => ({
  queryKey: ["email-original", cardId, messageId, pictures, quoted],
  queryFn: () =>
    engine.request("approval.original", {
      approval_id: cardId,
      message_id: messageId,
      pictures,
      quoted,
    }),
  staleTime: Infinity,
  retry: false,
});

/** The thread oldest first: each message a line, the newest one the rep didn't send open. */
function Thread({ cardId }: { cardId: string }) {
  const engine = useEngine();
  const read = useQuery(threadQuery(engine, cardId));
  if (read.isError)
    return (
      <p role="alert" className="m-0 text-ink-2">
        Atlas couldn&apos;t open the thread. {reason(read.error)}
      </p>
    );
  if (!read.data)
    return (
      <p role="status" className="m-0 text-ink-3">
        Opening the thread
      </p>
    );
  const messages = read.data.messages;
  const answered = messages.filter((message) => !message.mine).at(-1) ?? messages.at(-1);
  return (
    <ol aria-label="The thread" className="m-0 flex list-none flex-col gap-1 p-0">
      {messages.map((message) => (
        <li key={message.message_id}>
          <InThread
            cardId={cardId}
            message={message}
            opensAtFirst={message.message_id === answered?.message_id}
          />
        </li>
      ))}
    </ol>
  );
}

/** One message of the thread: a line with who and when and its opening words, or whole. */
function InThread({
  cardId,
  message,
  opensAtFirst,
}: {
  cardId: string;
  message: ThreadMessage;
  opensAtFirst: boolean;
}) {
  const [open, setOpen] = useState(opensAtFirst);
  const who = message.draft ? "Your unsent draft" : message.mine ? "You" : nameOf(message.sender);
  return (
    <div
      className={cn(
        "flex flex-col gap-1.5 rounded-[6px] bg-paper-2 px-2.5 py-1.5",
        open && "shadow-[inset_0_0_0_1px_var(--color-hair)]",
      )}
    >
      <button
        type="button"
        aria-expanded={open}
        aria-label={`${who}, ${whenSent(message.date)}`}
        onClick={() => setOpen(!open)}
        className="flex min-w-0 items-baseline gap-2 text-left focus-visible:outline-none"
      >
        <b className="flex-none font-medium text-ink-2">{who}</b>
        <span className="min-w-0 flex-1 truncate text-ink-3">{open ? "" : message.preview}</span>
        <span className="flex-none text-ink-3">{whenSent(message.date)}</span>
      </button>
      {open && (
        <WholeEmail
          cardId={cardId}
          messageId={message.message_id}
          title={who}
          whose={message.mine ? "your" : "their"}
        />
      )}
    </div>
  );
}

/** One message whole: run sealed in a frame as tall as its words, which the user can drag taller;
 * `whose` names it while it opens, or when it can't. */
function WholeEmail({
  cardId,
  messageId,
  title,
  whose,
}: {
  cardId: string;
  messageId: string | null;
  title: string;
  whose: "your" | "their";
}) {
  const engine = useEngine();
  const [pictures, setPictures] = useState(false);
  const [quoted, setQuoted] = useState(false);
  const found = useQuery(originalQuery(engine, cardId, messageId, pictures, quoted));
  const page = found.data?.page;
  const served = useQuery({
    queryKey: ["email-original-page", cardId, messageId, pictures, quoted],
    queryFn: () => window.atlas.pages.serve(page ?? ""),
    enabled: page !== undefined,
    staleTime: Infinity,
    // Main keeps only its newest pages, so an address isn't kept past this view: shown again,
    // the email asks for a fresh one rather than one main may have let go ("Not found").
    gcTime: 0,
    retry: false,
  });
  const failed = found.error ?? served.error;
  if (failed)
    return (
      <p role="alert" className="m-0 text-ink-2">
        Atlas couldn&apos;t open {whose} email. {reason(failed)}
      </p>
    );
  if (!found.data || served.data === undefined)
    return (
      <p role="status" className="m-0 text-ink-3">
        Opening {whose} email
      </p>
    );
  const shown = { ...found.data, url: served.data };
  return (
    <div className="flex flex-col gap-1.5">
      <div
        className="min-h-[96px] resize-y overflow-hidden rounded-[6px] bg-white shadow-[inset_0_0_0_1px_var(--color-hair)]"
        style={{ height: heightOf(shown.lines) }}
      >
        <iframe
          title={title}
          src={shown.url}
          // Nothing in it runs; a link it opens goes to the rep's browser.
          sandbox="allow-popups"
          className="block h-full w-full"
        />
      </div>
      {(shown.pictures_left_out > 0 || (shown.has_quoted && !quoted)) && (
        <p className="m-0 flex flex-wrap items-baseline gap-x-3 text-ink-3">
          {shown.pictures_left_out > 0 && (
            <span>
              {shown.pictures_left_out === 1
                ? "1 picture is hidden."
                : `${shown.pictures_left_out} pictures are hidden.`}{" "}
              <TextButton onClick={() => setPictures(true)}>Show pictures</TextButton>
            </span>
          )}
          {shown.has_quoted && !quoted && (
            <TextButton onClick={() => setQuoted(true)}>Show the earlier emails in it</TextButton>
          )}
        </p>
      )}
    </div>
  );
}

function TextButton({
  expanded,
  onClick,
  onAhead,
  children,
}: {
  expanded?: boolean;
  onClick: () => void;
  /** The pointer or the keyboard came to it: read what it opens ahead. */
  onAhead?: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-expanded={expanded}
      onClick={onClick}
      onPointerEnter={onAhead}
      onFocus={onAhead}
      className={cn(
        "self-start rounded-[4px] text-ink underline decoration-hair underline-offset-[3px] hover:decoration-ink",
        // A quiet keyboard mark: focus comes back to the button when the window is brought
        // forward, which would otherwise frame it in black.
        "focus-visible:bg-paper-3 focus-visible:outline-none",
      )}
    >
      {children}
    </button>
  );
}

/** A frame about as tall as the message's lines of words, within reason. */
const heightOf = (lines: number): number => Math.min(520, Math.max(120, 36 + lines * 22));

/** "Priya Shah <priya@acme.com>" as "Priya Shah"; an address alone as itself. */
function nameOf(sender: string): string {
  const named = /^\s*"?([^"<]+?)"?\s*</.exec(sender);
  return named?.[1] ?? sender.replace(/[<>]/g, "").trim();
}

/** A mail service's date ("Mon, 13 Oct 2026 15:02:00 -0700") as the app says times. */
function whenSent(date: string): string {
  const at = new Date(date);
  return Number.isNaN(at.getTime()) ? date : whenOf(at);
}
