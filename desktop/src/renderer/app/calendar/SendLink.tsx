// Send a call's link to someone not on the invite: pick them (the first of the Rolodex's Everyone,
// in its order, or an email),
// and the engine drafts the email with the link as a card on Approvals for the rep's yes
// (calendar.send_link; Akash, 2026-10-11: forwarding links is part of the calendar, done by
// picking, not typing out a request).
import { useState } from "react";
import type { Meeting } from "../../api/meetings";
import { personOf } from "../../api/rolodex";
import { useListRows } from "../../api/rolodex-pages";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { meetingName } from "./calendar-words";

/** How many of Everyone's first rows are read for the four offered: some may be on the invite. */
const OFFERED = 12;

export function SendLink({ m }: { m: Meeting }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const people = (useListRows("all", OFFERED).data?.rows ?? []).map(personOf);
  const sources = useSources();
  const [sending, setSending] = useState(false);
  const invited = new Set(m.attendees.map((a) => a.toLowerCase()));
  const choices = people
    .filter(
      (p) =>
        p.email &&
        !invited.has(p.email.toLowerCase()) &&
        !invited.has((p.name ?? "").toLowerCase()),
    )
    .slice(0, 4);
  // The engine drafts it as a card before it answers, so the toast's promise holds; the rep
  // stays here.
  const send = async (to: string) => {
    if (!to.trim() || !sources.sendLink || sending) return;
    setSending(true);
    const sent = await attempt(sources.sendLink(m.id, [to.trim()]));
    if (sent.ok) {
      toast(
        `Atlas drafted the email with the link to ${meetingName(m)}. It waits in Needs you for your yes.`,
      );
      setOpen(false);
      setTyped("");
    } else
      toast(
        `Atlas couldn't draft the email: ${sent.error instanceof Error ? sent.error.message : sent.error}`,
      );
    setSending(false);
  };
  if (!open)
    return (
      <Button variant="ghost" size="sm" onClick={() => setOpen(true)}>
        <Icon name="link" size="xs" />
        Send the link
      </Button>
    );
  return (
    <div
      role="group"
      aria-label="Send the link to"
      className="flex basis-full flex-wrap items-center gap-1.5 pt-1"
    >
      <span className="text-faint text-ink-3">Send the link to</span>
      {choices.map((p) => (
        <button
          data-raw="chip"
          key={p.id}
          type="button"
          disabled={sending}
          onClick={() => void send(p.email)}
          className="inline-flex h-7 items-center rounded-full px-2.5 text-meta text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:text-ink"
        >
          {p.name ?? p.email}
        </button>
      ))}
      <input
        aria-label="Email to send the link to"
        value={typed}
        placeholder="or an email"
        onChange={(e) => setTyped(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") void send(typed);
          if (e.key === "Escape") setOpen(false);
        }}
        className="h-7 w-[160px] rounded-full bg-paper px-2.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-3 focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
      />
    </div>
  );
}
