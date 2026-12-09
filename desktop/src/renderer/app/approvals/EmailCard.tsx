// An email card's body: clean read-only headers and an email body editable in place while it waits.
import { useState } from "react";
import { useDraftFields } from "../../store/card-drafts";
import type { ApprovalCard, EmailDraft, EmailEdits } from "../../../contract/generated";
import { cn } from "../../lib/utils";
import { ReplyingTo } from "./email-thread";
import { EmailWords, SignedOff } from "./email-words";
import { CardFiles, type FilesOff } from "./card-files";
import { Changed, Lines, revisedLabels } from "./card-parts";
import {
  InPlacePreview,
  type InPlaceProps,
  InPlaceWords,
  sendsOnModEnter,
  useLeaveAfterPress,
  useReport,
} from "./in-place";

function EmailMeta({
  card,
  email,
  marked,
}: {
  card: ApprovalCard;
  email: EmailDraft;
  marked: readonly string[];
}) {
  const lines: [string, string][] = [
    ["From", card.acts_from ?? ""],
    ["To", email.to.join(", ")],
    ["Cc", email.cc.join(", ")],
    ["Bcc", email.bcc.join(", ")],
    ["Subject", email.subject],
  ];
  const filled = lines.filter(([, value]) => value);
  if (filled.length === 0) return null;
  return (
    <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 border-b border-hair-2 pb-2.5 text-meta leading-[1.45]">
      {filled.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-ink-3">{label}</dt>{" "}
          <dd
            data-field={label}
            className={cn(
              "m-0 min-w-0 [overflow-wrap:anywhere]",
              label === "Subject" ? "font-medium text-ink" : "text-ink-2",
            )}
          >
            {marked.includes(label) ? <Changed>{value}</Changed> : value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function EmailShown({
  card,
  email,
  off,
}: {
  card: ApprovalCard;
  email: EmailDraft;
  off: FilesOff;
}) {
  const marked = card.status === "pending" ? revisedLabels(card.changed_in_revision) : [];
  const words = (
    <div data-field="Body">
      <EmailWords body={email.body} signature={email.signature ?? ""} footer={email.footer ?? ""} />
    </div>
  );
  return (
    <div className="flex flex-col gap-2.5">
      <EmailMeta card={card} email={email} marked={marked} />
      {email.replying_to && <ReplyingTo cardId={card.id} answered={email.replying_to} />}
      {marked.includes("Body") ? <Changed block>{words}</Changed> : words}
      <CardFiles card={card} files={email.attached ?? []} label="Attached" off={off} />
    </div>
  );
}

export function WhatChanged({ before, after }: { before: EmailDraft; after: EmailDraft }) {
  const [open, setOpen] = useState(false);
  const attached = (email: EmailDraft) =>
    (email.attached ?? []).map((file) => file.name).join(", ");
  const parts: [label: string, then: string, now: string][] = [
    ["To", before.to.join(", "), after.to.join(", ")],
    ["Cc", before.cc.join(", "), after.cc.join(", ")],
    ["Bcc", before.bcc.join(", "), after.bcc.join(", ")],
    ["Subject", before.subject, after.subject],
    ["Attached", attached(before), attached(after)],
  ];
  const was = parts
    .filter(([, then, now]) => then !== now)
    .map(([label, then]): [string, string] => [label, then || "(none)"]);
  const bodyChanged = before.body !== after.body;
  if (!was.length && !bodyChanged) return null;
  return (
    <section aria-label="What you changed" className="flex flex-col gap-1.5 text-meta">
      <p className="m-0 text-ink-3">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="text-ink-3 underline decoration-hair underline-offset-[3px] hover:text-ink"
        >
          {open ? "Hide what changed" : "See what changed"}
        </button>
      </p>
      {open && (
        <div className="flex flex-col gap-1.5 rounded-inset bg-paper px-3 py-2 text-ink-3">
          <p className="m-0 font-medium text-ink-2">As Atlas wrote it</p>
          {was.length > 0 && <Lines lines={was} />}
          {bodyChanged && (
            <p className="m-0 whitespace-pre-wrap [overflow-wrap:anywhere]">{before.body}</p>
          )}
        </div>
      )}
    </section>
  );
}

/** Send and Save to Drafts use the body the user edited and the files still shown. */
export function EmailInPlace({
  card,
  email,
  off,
  report,
  onSend,
  marked,
}: InPlaceProps & { card: ApprovalCard; email: EmailDraft; off: FilesOff }) {
  const [writing, setWriting] = useState(false);
  const leave = useLeaveAfterPress(() => setWriting(false));
  const [draft, setDraft] = useDraftFields({ body: email.body });
  const edits: EmailEdits = {};
  if (draft.body !== email.body) edits.body = draft.body;
  useReport({ edits, ready: true }, report);
  return (
    <div className="flex flex-col gap-2.5" onKeyDown={sendsOnModEnter(onSend)}>
      <EmailMeta card={card} email={email} marked={marked} />
      {email.replying_to && <ReplyingTo cardId={card.id} answered={email.replying_to} />}
      {writing ? (
        <>
          <InPlaceWords
            label="Body"
            rows={8}
            value={draft.body}
            changed={marked.includes("Body")}
            focused
            onChange={(body) => setDraft({ body })}
            onBlur={leave}
          />
          <SignedOff signature={email.signature ?? ""} footer={email.footer ?? ""} />
        </>
      ) : (
        <div className="group relative">
          <span
            aria-hidden="true"
            className="pointer-events-none absolute top-1.5 right-2 text-faint text-ink-3 opacity-0 transition-opacity [@media(hover:hover)]:group-hover:opacity-100"
          >
            Click to edit
          </span>
          <InPlacePreview
            label="Body"
            changed={marked.includes("Body")}
            onEdit={() => setWriting(true)}
          >
            <EmailWords
              body={draft.body}
              signature={email.signature ?? ""}
              footer={email.footer ?? ""}
            />
          </InPlacePreview>
        </div>
      )}
      <CardFiles card={card} files={email.attached ?? []} label="Attached" off={off} />
    </div>
  );
}
