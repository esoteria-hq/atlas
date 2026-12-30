// An email card's body: who it goes to, and its words, all changed in place while it waits.
import { type ReactNode, useState } from "react";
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
import { FaceStack } from "./card-people";
import { CardFiles, type FilesOff } from "./card-files";
import { Changed, Lines, revisedLabels } from "./card-parts";
import { PeopleLine, TitleInput } from "./edit-line";
import {
  EditCue,
  InPlacePreview,
  type InPlaceProps,
  InPlaceWords,
  sendsOnModEnter,
  useLeaveAfterPress,
  useReport,
} from "./in-place";
import { Select } from "../../components/ui/select";
import { PRESS_ROOM } from "../../components/ui/press-room";

type Line = "To" | "Cc" | "Bcc";
const LINES = ["To", "Cc", "Bcc"] as const satisfies readonly Line[];

interface Changing {
  from: string;
  onFrom: (address: string) => void;
  onPeople: (line: Line, people: string[]) => void;
  onTyping: (line: Line, typing: boolean) => void;
}

/** Who it goes to and from. While it waits each person is taken off at their face and others are
 * added by name; Cc and Bcc stand at the end of To until there is someone in them. */
function EmailMeta({
  card,
  email,
  marked,
  changing = null,
}: {
  card: ApprovalCard;
  email: EmailDraft;
  marked: readonly string[];
  changing?: Changing | null;
}) {
  const [opened, setOpened] = useState<readonly Line[]>([]);
  const people = { To: email.to, Cc: email.cc, Bcc: email.bcc };
  const fromOptions = email.from_options ?? [];
  const canPickFrom = changing !== null && fromOptions.length > 1;
  const readOnlyFrom =
    email.from_address && email.from_address !== card.account
      ? email.from_address
      : (card.acts_from ?? "");
  const shown = (label: string, value: ReactNode) =>
    marked.includes(label) ? <Changed>{value}</Changed> : value;
  const from = canPickFrom ? (
    <Select
      size="sm"
      aria-label="From"
      value={changing.from || fromOptions[0]?.address || ""}
      onChange={(event) => changing.onFrom(event.target.value)}
    >
      {fromOptions.map((option) => (
        <option key={`${option.connection_id}:${option.address}`} value={option.address}>
          {option.label}
        </option>
      ))}
    </Select>
  ) : (
    readOnlyFrom && shown("From", readOnlyFrom)
  );
  const lines = LINES.filter(
    (line) => people[line].length > 0 || (changing && (line === "To" || opened.includes(line))),
  );
  if (!from && lines.length === 0) return null;
  // The face says who it goes to; the labels are drawn once there is more than that to tell apart.
  const labelled = !!from || lines.length > 1;
  const folded = changing ? LINES.filter((line) => !lines.includes(line)) : [];
  return (
    <dl className="m-0 grid min-w-0 grid-cols-[auto_minmax(0,max-content)_1fr] items-baseline gap-x-2.5 gap-y-1 text-meta leading-6">
      {from && (
        <div className="contents">
          <dt className="text-ink-3">From</dt>{" "}
          <dd
            data-field="From"
            className="col-span-2 m-0 min-w-0 text-ink-2 [overflow-wrap:anywhere]"
          >
            {from}
          </dd>
        </div>
      )}
      {lines.map((line) => (
        <div key={line} className="contents">
          <dt className={labelled ? "text-ink-3" : "sr-only"}>{line}</dt>{" "}
          <dd
            data-field={line}
            className={cn(
              "m-0 min-w-0 text-ink-2 [overflow-wrap:anywhere]",
              line === "To" && folded.length > 0
                ? !labelled && "col-span-2"
                : labelled
                  ? "col-span-2"
                  : "col-span-3",
            )}
          >
            {changing ? (
              shown(
                line,
                <PeopleLine
                  label={line}
                  people={people[line]}
                  start={opened.includes(line)}
                  onChange={(next) => changing.onPeople(line, next)}
                  onTyping={(typing) => changing.onTyping(line, typing)}
                />,
              )
            ) : (
              <span className="flex items-start gap-2">
                <FaceStack addresses={people[line]} />
                <span>{shown(line, people[line].join(", "))}</span>
              </span>
            )}
          </dd>
          {line === "To" && folded.length > 0 && (
            <span className="flex gap-2.5">
              {folded.map((each) => (
                <button
                  key={each}
                  type="button"
                  data-raw="word"
                  aria-label={`Add ${each}`}
                  onClick={() => setOpened([...opened, each])}
                  className="text-ink-3 transition-colors hover:text-ink"
                >
                  {each}
                </button>
              ))}
            </span>
          )}
        </div>
      ))}
    </dl>
  );
}

/** A new email's subject is written where it stands; a reply's keeps its thread's. */
function Subject({
  subject,
  marked,
  onChange,
}: {
  subject: string;
  marked: readonly string[];
  onChange?: ((subject: string) => void) | undefined;
}) {
  if (!subject && !onChange) return null;
  const changed = marked.includes("Subject");
  return (
    <dl className="m-0 text-row leading-snug">
      <dt className="sr-only">Subject</dt>{" "}
      <dd data-field="Subject" className="m-0 font-medium text-ink [overflow-wrap:anywhere]">
        {onChange ? (
          <TitleInput label="Subject" value={subject} changed={changed} onChange={onChange} />
        ) : changed ? (
          <Changed>{subject}</Changed>
        ) : (
          subject
        )}
      </dd>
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
        className={cn(
          PRESS_ROOM,
          "rounded-[4px] text-ink-2 underline decoration-hair underline-offset-[3px] hover:text-ink hover:decoration-ink focus-visible:bg-paper-3 focus-visible:outline-none",
        )}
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
      <EmailWords
        body={email.body}
        signature={email.signature ?? ""}
        signatureRemoved={email.signature_removed ?? false}
        footer={email.footer ?? ""}
      />
    </div>
  );
  return (
    <div className="flex flex-col gap-3">
      <EmailMeta card={card} email={email} marked={marked} />
      <Subject subject={email.subject} marked={marked} />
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
          className={cn(
            PRESS_ROOM,
            "text-ink-3 underline decoration-hair underline-offset-[3px] hover:text-ink",
          )}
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
  const [typing, setTyping] = useState<readonly Line[]>([]);
  const written = {
    to: email.to.join("\n"),
    cc: email.cc.join("\n"),
    bcc: email.bcc.join("\n"),
    subject: email.subject,
  };
  const [draft, setDraft] = useDraftFields({
    ...written,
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
  const people = {
    to: draft.to.split("\n").filter(Boolean),
    cc: draft.cc.split("\n").filter(Boolean),
    bcc: draft.bcc.split("\n").filter(Boolean),
  };
  for (const line of ["to", "cc", "bcc"] as const)
    if (draft[line] !== written[line]) edits[line] = people[line];
  const newSubject = !email.thread_id && !email.replying_to;
  if (newSubject && draft.subject !== email.subject) edits.subject = draft.subject.trim();
  const whole = people.to.length > 0 && typing.length === 0;
  useReport({ edits, ready: whole && (!newSubject || !!draft.subject.trim()) }, report);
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
    <div className="flex flex-col gap-3" onKeyDown={sendsOnModEnter(onSend)}>
      <EmailMeta
        card={card}
        email={{ ...email, ...people }}
        marked={marked}
        changing={{
          from: draft.from_address,
          onFrom: (from_address) => setDraft((prev) => ({ ...prev, from_address })),
          onPeople: (line, next) => {
            const field = line.toLowerCase();
            setDraft((prev) => ({ ...prev, [field]: next.join("\n") }));
          },
          onTyping: (line, now) =>
            setTyping((all) => [...all.filter((one) => one !== line), ...(now ? [line] : [])]),
        }}
      />
      <Subject
        subject={newSubject ? draft.subject : email.subject}
        marked={marked}
        onChange={newSubject ? (subject) => setDraft((prev) => ({ ...prev, subject })) : undefined}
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
          <EditCue />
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
        <div className="flex flex-col gap-2">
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
      <p data-draft-voice="" className="sr-only">
        Drafted in your voice
      </p>
    </div>
  );
}
