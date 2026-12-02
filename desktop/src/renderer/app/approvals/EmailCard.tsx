// An email card's body: the email exactly as it would go (its words as they will arrive, the email
// a reply answers, readable whole in the card, the files it carries, which come off with ✕), its
// fields editable in place while it waits (`in-place.tsx`).
import { useState } from "react";
import { useDraftFields } from "../../store/card-drafts";
import type { ApprovalCard, EmailDraft, EmailEdits } from "../../../contract/generated";
import { AddressField } from "./address-field";
import { ReplyingTo } from "./email-thread";
import { EmailWords, SignedOff } from "./email-words";
import { CardFiles, type FilesOff } from "./card-files";
import { Changed, Lines, revisedLabels } from "./card-parts";
import {
  InPlaceField,
  InPlacePreview,
  type InPlaceProps,
  InPlaceWords,
  sendsOnModEnter,
  useLeaveAfterPress,
  useReport,
} from "./in-place";

/** The email as it would go, under the card's heading: who it goes from (when the rep has more
 * than one account) and to, its subject, the email a reply answers, the words as they will arrive
 * under the rep's own signature (and a campaign's footer), and the files it carries (those `off` hasn't taken off). Sent
 * after the rep's edits, it can show what they changed. */
export function EmailShown({
  card,
  email,
  off,
}: {
  card: ApprovalCard;
  email: EmailDraft;
  off: FilesOff;
}) {
  const lines: [string, string][] = [
    // Only when the rep has more than one account it could go from.
    ["From", card.acts_from ?? ""],
    ["To", email.to.join(", ")],
    ["Cc", email.cc.join(", ")],
    ["Bcc", email.bcc.join(", ")],
    ["Subject", email.subject],
  ];
  const marked = card.status === "pending" ? revisedLabels(card.changed_in_revision) : [];
  const words = (
    <div data-field="Body">
      <EmailWords body={email.body} signature={email.signature ?? ""} footer={email.footer ?? ""} />
    </div>
  );
  return (
    <div className="flex flex-col gap-2">
      <Lines lines={lines} marked={marked} />
      {email.replying_to && <ReplyingTo cardId={card.id} answered={email.replying_to} />}
      {marked.includes("Body") ? <Changed block>{words}</Changed> : words}
      <CardFiles card={card} files={email.attached ?? []} label="Attached" off={off} />
    </div>
  );
}

/** What the rep changed in an email before it went: each part as Atlas wrote it, a tap away. */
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

const ADDRESS_FIELDS = ["to", "cc", "bcc"] as const;

/** The email as it would go, its fields editable in place while it waits, its words shown as they
 * will arrive until clicked into: Send and Save to Drafts
 * use the fields the user changed and the files still shown. */
export function EmailInPlace({
  card,
  email,
  off,
  report,
  onSend,
  marked,
}: InPlaceProps & { card: ApprovalCard; email: EmailDraft; off: FilesOff }) {
  // What the user changed is measured against the email as it showed when they began: a change
  // in words landing meanwhile is never undone by fields they didn't touch.
  const [opened] = useState(email);
  // Its words show as they will arrive until the user clicks into them (Grok Bot's preview and
  // edit), and again once they leave them: after the click that took them away has landed.
  const [writing, setWriting] = useState(false);
  const leave = useLeaveAfterPress(() => setWriting(false));
  // An empty Cc stays out of the way until the user adds someone (the user, 2026-11-06).
  const [ccOpen, setCcOpen] = useState(false);
  const [draft, setDraft] = useDraftFields({
    to: email.to.join(", "),
    cc: email.cc.join(", "),
    bcc: email.bcc.join(", "),
    subject: email.subject,
    body: email.body,
  });
  const addressesIn = (field: (typeof ADDRESS_FIELDS)[number]) =>
    draft[field]
      .split(",")
      .map((address) => address.trim())
      .filter(Boolean);
  const edits: EmailEdits = {};
  for (const field of ADDRESS_FIELDS) {
    const addresses = addressesIn(field);
    if (addresses.join(", ") !== opened[field].join(", ")) edits[field] = addresses;
  }
  if (draft.subject !== opened.subject) edits.subject = draft.subject;
  if (draft.body !== opened.body) edits.body = draft.body;
  useReport({ edits, ready: true }, report);
  const field = (name: keyof typeof draft, label: string, placeholder?: string) => {
    // An address line suggests people from the Rolodex as the user types in it.
    const Field = name === "subject" ? InPlaceField : AddressField;
    return (
      <Field
        label={label}
        value={draft[name]}
        changed={marked.includes(label)}
        placeholder={placeholder}
        onChange={(value) => setDraft({ ...draft, [name]: value })}
      />
    );
  };
  return (
    <div className="flex flex-col gap-2" onKeyDown={sendsOnModEnter(onSend)}>
      {/* Only when the user has more than one account it could go from. */}
      {card.acts_from && <p className="m-0 text-meta text-ink-3">From {card.acts_from}</p>}
      {field("to", "To")}
      {email.cc.length > 0 || draft.cc || ccOpen ? (
        field("cc", "Cc", "Add people")
      ) : (
        <button
          type="button"
          onClick={() => setCcOpen(true)}
          className="w-fit text-meta text-ink-3 hover:text-ink"
        >
          Add Cc
        </button>
      )}
      {(email.bcc.length > 0 || draft.bcc) && field("bcc", "Bcc")}
      {/* A reply keeps its thread's subject, so it stays in the thread. */}
      {email.thread_id ? (
        <Lines lines={[["Subject", email.subject]]} />
      ) : (
        field("subject", "Subject")
      )}
      {email.replying_to && <ReplyingTo cardId={card.id} answered={email.replying_to} />}
      {writing ? (
        <>
          <InPlaceWords
            label="Body"
            rows={8}
            value={draft.body}
            changed={marked.includes("Body")}
            focused
            onChange={(body) => setDraft({ ...draft, body })}
            onBlur={leave}
          />
          <SignedOff signature={email.signature ?? ""} footer={email.footer ?? ""} />
        </>
      ) : (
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
      )}
      <CardFiles card={card} files={email.attached ?? []} label="Attached" off={off} />
    </div>
  );
}
