// The email a reply card answers, and its thread, read right in the card, each message run sealed.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { EmailReplyingTo, ThreadMessage } from "../../../contract/generated";
import { type EngineClient, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { cn } from "../../lib/utils";
import { useRepZone } from "../../api/settings";
import type { Zone } from "../../lib/day-clock";
import { whenOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { PRESS_ROOM } from "../../components/ui/press-room";

export function ReplyingTo({
  cardId,
  answered,
  replyLink,
  mailbox,
}: {
  cardId: string;
  answered: EmailReplyingTo;
  replyLink?: string | null | undefined;
  mailbox?: string | null | undefined;
}) {
  const [open, setOpen] = useState(false);
  const many = (answered.messages ?? 1) > 1;
  const whose = answered.mine ? "your" : "their";
  const now = useMinute();
  const zone = useRepZone();
  const engine = useEngine();
  const queries = useQueryClient();
  // Read ahead, never kept on this computer (docs/adr/2026-10-24-the-desktop-keeps-a-page-copy.md).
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
            <span>· {whenSent(answered.date, now, zone)}</span>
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
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <TextButton expanded={open} onClick={() => setOpen(!open)} onAhead={readAhead}>
          {open
            ? many
              ? "Hide the thread"
              : `Hide ${whose} email`
            : many
              ? `Show the thread · ${answered.messages ?? 1} emails`
              : `Show ${whose} email`}
        </TextButton>
        {replyLink && (
          <a
            href={replyLink}
            target="_blank"
            rel="noopener noreferrer"
            className={cn(
              PRESS_ROOM,
              "rounded-[4px] text-ink-2 underline decoration-hair underline-offset-[3px] hover:text-ink hover:decoration-ink focus-visible:bg-paper-3 focus-visible:outline-none",
            )}
          >
            {mailbox ? `Open in ${mailbox}` : "Open original"}
          </a>
        )}
      </div>
    </section>
  );
}

const threadQuery = (engine: EngineClient, cardId: string) => ({
  queryKey: ["email-thread", cardId],
  queryFn: () => engine.request("approval.thread", { approval_id: cardId }),
  staleTime: Infinity,
  retry: false,
});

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
  const now = useMinute();
  const zone = useRepZone();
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
        aria-label={`${who}, ${whenSent(message.date, now, zone)}`}
        onClick={() => setOpen(!open)}
        className="flex min-w-0 items-baseline gap-2 text-left focus-visible:outline-none"
      >
        <b className="flex-none font-medium text-ink-2">{who}</b>
        <span className="min-w-0 flex-1 truncate text-ink-3">{open ? "" : message.preview}</span>
        <span className="flex-none text-ink-3">{whenSent(message.date, now, zone)}</span>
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
          // Nothing in it runs; a link it opens goes to the user's browser.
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
        PRESS_ROOM,
        "self-start rounded-[4px] text-ink underline decoration-hair underline-offset-[3px] hover:decoration-ink",
        // Focus returns to the button when the window comes forward; an outline would frame it.
        "focus-visible:bg-paper-3 focus-visible:outline-none",
      )}
    >
      {children}
    </button>
  );
}

const heightOf = (lines: number): number => Math.min(520, Math.max(120, 36 + lines * 22));

function nameOf(sender: string): string {
  const named = /^\s*"?([^"<]+?)"?\s*</.exec(sender);
  return named?.[1] ?? sender.replace(/[<>]/g, "").trim();
}

function whenSent(date: string, now: Date, zone: Zone): string {
  const at = new Date(date);
  return Number.isNaN(at.getTime()) ? date : whenOf(at, now, zone);
}
