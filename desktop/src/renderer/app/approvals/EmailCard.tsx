// An email card's body: clean read-only headers and an email body editable in place while it waits.
import { useState } from "react";
import { useDraftFields } from "../../store/card-drafts";
import type {
  ApprovalCard,
  EmailDraft,
  EmailEdits,
  EmailForwarding,
} from "../../../contract/generated";
import { cn } from "../../lib/utils";
import { ReplyingTo } from "./email-thread";
import { EmailWords, safeHttpUrl, SignedOff } from "./email-words";
import { SignalDiffView } from "./SignalDiffView";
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
  fromValue,
  onFromChange,
}: {
  card: ApprovalCard;
  email: EmailDraft;
  marked: readonly string[];
  fromValue?: string;
  onFromChange?: (address: string) => void;
}) {
  const fromOptions = email.from_options ?? [];
  const canPickFrom = onFromChange !== undefined && fromOptions.length > 1;
  const readOnlyFrom =
    email.from_address && email.from_address !== card.account
      ? email.from_address
      : (card.acts_from ?? "");
  const lines: [string, string][] = [
    ...(canPickFrom ? [] : ([["From", readOnlyFrom]] as [string, string][])),
    ["To", email.to.join(", ")],
    ["Cc", email.cc.join(", ")],
    ["Bcc", email.bcc.join(", ")],
    ["Subject", email.subject],
  ];
  const filled = lines.filter(([, value]) => value);
  if (!canPickFrom && filled.length === 0) return null;
  const selectedFrom = fromValue || email.from_address || fromOptions[0]?.address || "";
  return (
    <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 border-b border-hair-2 pb-2.5 text-meta leading-[1.45]">
      {canPickFrom && (
        <div className="contents">
          <dt className="text-ink-3">From</dt>{" "}
          <dd data-field="From" className="m-0 min-w-0 text-ink-2">
            <select
              aria-label="From"
              value={selectedFrom}
              onChange={(event) => onFromChange(event.target.value)}
              className="max-w-full rounded-[4px] border border-hair bg-paper px-1.5 py-0.5 text-meta text-ink-2 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ink-3"
            >
              {fromOptions.map((option) => (
                <option key={`${option.connection_id}:${option.address}`} value={option.address}>
                  {option.label}
                </option>
              ))}
            </select>
          </dd>
        </div>
      )}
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

function Forwarding({ forwarding }: { forwarding: EmailForwarding }) {
  const skipped = forwarding.skipped_attachments ?? [];
  return (
    <section
      aria-label="Forwarding"
      className="flex flex-col gap-1.5 rounded-inset bg-paper px-3 py-2 text-meta"
    >
      <p className="m-0 flex flex-wrap items-baseline gap-x-1.5 text-ink-3">
        <span>Forwarding from</span>{" "}
        <b className="font-medium text-ink-2 [overflow-wrap:anywhere]">{forwarding.sender}</b>
        {forwarding.date && (
          <>
            {" "}
            <span>· {forwarding.date}</span>
          </>
        )}
      </p>
      {forwarding.preview && (
        <p className="m-0 line-clamp-2 text-ink-3 [overflow-wrap:anywhere]">{forwarding.preview}</p>
      )}
      {skipped.length > 0 && (
        <p className="m-0 text-ink-3">Not attached (over 2 MB): {skipped.join(", ")}</p>
      )}
    </section>
  );
}

function ReplyLinkRow({
  replyLink,
  mailbox,
}: {
  replyLink: string;
  mailbox?: string | null | undefined;
}) {
  return (
    <section
      aria-label="In reply to"
      className="flex flex-wrap items-baseline gap-x-2 rounded-inset bg-paper px-3 py-2 text-meta text-ink-3"
    >
      <span>In reply to</span>
      <a
        href={replyLink}
        target="_blank"
        rel="noopener noreferrer"
        className="rounded-[4px] text-ink-2 underline decoration-hair underline-offset-[3px] hover:text-ink hover:decoration-ink focus-visible:bg-paper-3 focus-visible:outline-none"
      >
        {mailbox ? `Open in ${mailbox}` : "Open original"}
      </a>
    </section>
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
  const replyLink = safeHttpUrl(email.reply_link);
  const words = (
    <div data-field="Body">
      {email.signal_context ? (
        <SignalDiffView email={email} />
      ) : (
        <EmailWords
          body={email.body}
          signature={email.signature ?? ""}
          signatureRemoved={email.signature_removed ?? false}
          footer={email.footer ?? ""}
        />
      )}
    </div>
  );
  return (
    <div className="flex flex-col gap-2.5">
      <EmailMeta card={card} email={email} marked={marked} />
      {email.replying_to ? (
        <ReplyingTo
          cardId={card.id}
          answered={email.replying_to}
          replyLink={replyLink}
          mailbox={email.mailbox}
        />
      ) : (
        replyLink && <ReplyLinkRow replyLink={replyLink} mailbox={email.mailbox} />
      )}
      {marked.includes("Body") ? <Changed block>{words}</Changed> : words}
      {email.forwarding && <Forwarding forwarding={email.forwarding} />}
      <CardFiles card={card} files={email.attached ?? []} label="Attached" off={off} />
    </div>
  );
}

export function WhatChanged({ before, after }: { before: EmailDraft; after: EmailDraft }) {
  const [open, setOpen] = useState(false);
  const attached = (email: EmailDraft) =>
    (email.attached ?? []).map((file) => file.name).join(", ");
  const parts: [label: string, then: string, now: string][] = [
    ["From", before.from_address ?? "", after.from_address ?? ""],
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

/** Send and Save to Drafts use the body and sender the user edited and the files still shown. */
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
  const initialFrom = email.from_address ?? email.from_options?.[0]?.address ?? "";
  const initialRemoveSignature = email.signature_removed ?? false;
  const initialRemoveFlag = initialRemoveSignature ? "1" : "";
  const replyLink = safeHttpUrl(email.reply_link);
  const [draft, setDraft] = useDraftFields({
    body: email.body,
    from_address: initialFrom,
    remove_signature: initialRemoveFlag,
  });
  const removeSignature = draft.remove_signature === "1";
  const edits: EmailEdits = {};
  if (draft.body !== email.body) edits.body = draft.body;
  if (draft.from_address !== initialFrom) edits.from_address = draft.from_address;
  if (removeSignature !== initialRemoveSignature) {
    edits.remove_signature = removeSignature;
  }
  useReport({ edits, ready: true }, report);
  const hasSignature = Boolean(email.signature?.trim());
  const hasSignOff = hasSignature || Boolean(email.footer?.trim());
  const toggleSignature = hasSignature
    ? () =>
        setDraft((prev) => ({
          ...prev,
          remove_signature: prev.remove_signature === "1" ? "" : "1",
        }))
    : undefined;
  return (
    <div className="flex flex-col gap-2.5" onKeyDown={sendsOnModEnter(onSend)}>
      <EmailMeta
        card={card}
        email={email}
        marked={marked}
        fromValue={draft.from_address}
        onFromChange={(from_address) => setDraft((prev) => ({ ...prev, from_address }))}
      />
      {email.replying_to ? (
        <ReplyingTo
          cardId={card.id}
          answered={email.replying_to}
          replyLink={replyLink}
          mailbox={email.mailbox}
        />
      ) : (
        replyLink && <ReplyLinkRow replyLink={replyLink} mailbox={email.mailbox} />
      )}
      {writing ? (
        <InPlaceWords
          label="Body"
          rows={8}
          value={draft.body}
          changed={marked.includes("Body")}
          focused
          onChange={(body) => setDraft((prev) => ({ ...prev, body }))}
          onBlur={leave}
        />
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
            <EmailWords body={draft.body} />
          </InPlacePreview>
        </div>
      )}
      {hasSignOff && (
        <div className="flex flex-col gap-2 pl-3.5">
          <SignedOff
            signature={email.signature ?? ""}
            signatureRemoved={removeSignature}
            onToggleSignature={toggleSignature}
            footer={email.footer ?? ""}
          />
        </div>
      )}
      {email.forwarding && <Forwarding forwarding={email.forwarding} />}
      <CardFiles card={card} files={email.attached ?? []} label="Attached" off={off} />
    </div>
  );
}
