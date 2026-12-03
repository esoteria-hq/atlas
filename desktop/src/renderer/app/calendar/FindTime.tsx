// Find a time (picking a time block is easier than typing one): who, how long,
// then the free blocks to pick from, clear of the rep's calendars and, where Atlas can see them
// (calendar.free_busy), the guests', naming each guest it can't see. One block sends the invite (with a call link); two or three become the email
// offering them, drafted by the engine as a card on Approvals (calendar.offer); when a guest's reply
// picks one, a card to book it with a call link waits there too. Setting the time by hand is the
// fallback (NewMeetingForm). Free time is only what the rep's own calendar vouches for: when Atlas
// couldn't read it there are no free blocks, only the words saying so; when it read only part (or
// one of the rep's other calendars couldn't say), the blocks it found show under a note that says so.
// Its say phrases, said through Compose, do what clicking them does: a pressed "Send the invite"
// sends at once, however many guests, and a spoken one waits out only Compose's phrase Undo, as
// every spoken send does, and is sent as spoken; past ten guests the engine's floor puts a spoken
// invite on its card in Needs you instead (decision 2026-11-03,
// .scratch/verification-2026-11-03/issues/16-big-sends-card.md).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { Busy, FreeBusyRead, MeetingsRead } from "../../api/meetings";
import type { Person } from "../../api/people";
import { useSources } from "../../api/sources";
import { usd } from "../../api/worth";
import { Icon } from "../../components/icon";
import { OpenLayer } from "../../components/open-layer";
import { type Sayable, SayHint } from "../../components/say";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { toast } from "../../components/toast";
import type { CalendarAccount, DecisionBy } from "../../../contract/generated";
import { clockAt } from "../../../shared/clock-words";
import { dayName, type FreeBlock, freeDays, holdsTime, unnamedBusy } from "./free-blocks";
import { type Guest, GuestsField } from "./GuestsField";
import { bestBlock, type DayBusy, WeekPicker } from "./WeekPicker";

const LENGTHS = [15, 30, 45, 60] as const;
/** Times one email offers at most. */
const OFFER_MAX = 3;
const RANGE_MS = 35 * 864e5;
/** Weeks ahead Find a time pages to. */
const WEEKS_AHEAD = 3;

const keyOf = (b: FreeBlock) => b.start.toISOString();

/** How far the rep's own calendar read vouches for free time: not at all when it failed (or no
 * calendar is connected), with a caveat when the provider sent only part of the range or the busy
 * read couldn't hear from every calendar of the rep's. */
function ownReadOf(
  own: {
    isPending: boolean;
    isError: boolean;
    data: MeetingsRead | null | undefined;
  },
  busy: FreeBusyRead | null,
): "reading" | "failed" | "partial" | "read" {
  if (own.isPending) return "reading";
  const read = own.data;
  if (own.isError || !read || read.calendar_problem || read.calendar === "off") return "failed";
  return read.incomplete || busy?.incomplete ? "partial" : "read";
}
function dayStart(now: number): number {
  const d = new Date(now);
  d.setHours(0, 0, 0, 0);
  return d.getTime();
}
function weekStart(now: number, week: number): number {
  if (week === 0) return now;
  const d = new Date(now);
  d.setHours(0, 0, 0, 0);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7) + 7 * week);
  return d.getTime();
}
const firstName = (name: string | null | undefined, email: string) =>
  (name ?? email.split("@")[0] ?? email).split(/\s+/)[0] ?? email;
const listed = (names: readonly string[]) =>
  names.length <= 1
    ? (names[0] ?? "")
    : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;

export function FindTime({
  account,
  people,
  now,
  onClose,
  onByHand,
}: {
  account: CalendarAccount | undefined;
  people: readonly Person[];
  now: number;
  onClose: () => void;
  onByHand: () => void;
}) {
  const sources = useSources();
  const navigator = useNavigator();
  const queries = useQueryClient();
  const [guests, setGuests] = useState<string[]>([]);
  // The guest the rep names to pick an offered time for everyone; "" while every guest must agree.
  const [decider, setDecider] = useState("");
  // The names of guests picked from the Rolodex search, who aren't among `people`.
  const [found, setFound] = useState<Record<string, string>>({});
  const [minutes, setMinutes] = useState<number>(30);
  const [picked, setPicked] = useState<FreeBlock[]>([]);
  const [week, setWeek] = useState(0);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [offering, setOffering] = useState(false);
  const [problem, setProblem] = useState("");
  const request = useRef(crypto.randomUUID());

  const from = dayStart(now);
  const own = useQuery({
    queryKey: ["meetings", "find-time", from],
    queryFn: () => sources.meetings(from, from + RANGE_MS),
  });
  // Busy times besides the selected calendar's meetings: the rep's other calendars, and guests'.
  const theirs = useQuery({
    queryKey: ["free-time", from, guests, account?.id],
    queryFn: () => sources.freeTime?.(guests, from, from + RANGE_MS, account?.id) ?? null,
    enabled: !!sources.freeTime,
  });
  const busyRead = theirs.data ?? null;

  const ownRead = ownReadOf(own, busyRead);
  const byEmail = (email: string) => people.find((p) => p.email === email);
  const fullName = (g: string) => byEmail(g)?.name ?? found[g] ?? null;
  const nameOf = (g: string) => firstName(fullName(g), g);
  const names = guests.map(nameOf);
  // Until the busy read answers, no guest is vouched for either way; a failed read sees no one.
  const settled = !!sources.freeTime && !theirs.isPending;
  const seen = settled ? guests.filter((g) => busyRead?.guests[g]) : [];
  const unseen = settled ? guests.filter((g) => !busyRead?.guests[g]) : [];
  const seenNames = seen.map(nameOf);
  const unseenNames = unseen.map(nameOf);
  const timeHeld = (own.data?.meetings ?? []).filter(holdsTime);
  const ownMeetings: Busy[] = timeHeld.map((m) => ({ start: m.start, end: m.end }));
  const guestsBusy = guests.flatMap((g) => busyRead?.guests[g] ?? []);
  const allBusy: Busy[] = [...ownMeetings, ...(busyRead?.mine ?? []), ...guestsBusy];
  // A later week starts on its Monday.
  const weekFrom = weekStart(now, week);
  const days = ownRead === "failed" ? [] : freeDays(now, minutes, allBusy, 5, weekFrom);
  // What the week view draws: the rep's meetings by name; their other calendars' busy time and
  // the guests' unnamed.
  const drawn: DayBusy[] = [
    ...timeHeld.map((m) => ({ start: m.start, end: m.end, title: m.title || "Busy" })),
    ...unnamedBusy(busyRead?.mine ?? [], ownMeetings),
    ...guestsBusy,
  ];
  const pick = bestBlock(days, allBusy, now);
  // The largest guest's open dollars, not their sum:
  // guests from one company are often on the same deal, so adding theirs up would count it twice.
  const openDeals = guests.reduce((n, g) => {
    const p = byEmail(g);
    return p?.openAmount && (!p.openCurrency || p.openCurrency.toUpperCase() === "USD")
      ? Math.max(n, p.openAmount)
      : n;
  }, 0);
  const defaultTitle = names.length ? `Call with ${listed(names)}` : "Call";

  const add = (guest: Guest) => {
    const email = guest.email.trim().replace(/[,;]$/, "");
    if (!email) return;
    const name = guest.name;
    if (name && !byEmail(email)) setFound((cur) => ({ ...cur, [email]: name }));
    setGuests((cur) => (cur.includes(email) ? cur : [...cur, email]));
    setPicked([]);
  };
  const toggle = (b: FreeBlock) =>
    setPicked((cur) =>
      cur.some((p) => keyOf(p) === keyOf(b))
        ? cur.filter((p) => keyOf(p) !== keyOf(b))
        : cur.length < OFFER_MAX
          ? [...cur, b].sort((x, y) => x.start.getTime() - y.start.getTime())
          : cur,
    );

  const book = async (by: DecisionBy) => {
    const block = picked[0];
    if (!block || !sources.createMeeting || busy) return;
    setBusy(true);
    setProblem("");
    const notMade = (error: unknown) => {
      setProblem(error instanceof Error ? error.message : "Atlas couldn't create this meeting.");
      setBusy(false);
    };
    const made = await attempt(
      sources.createMeeting({
        title: title.trim() || defaultTitle,
        start: block.start.toISOString(),
        end: block.end.toISOString(),
        connection_id: account?.id,
        attendees: guests,
        agenda: "",
        location: "",
        conference: true,
        request_id: request.current,
        by,
      }),
    );
    if (!made.ok) return notMade(made.error);
    const id = made.value;
    if (id === null) {
      onClose();
      toast(
        `The invite reaches ${guests.length} people, so it waits on its card in Needs you for your yes.`,
      );
      setBusy(false);
      return;
    }
    const reread = await attempt(queries.invalidateQueries({ queryKey: ["meetings"] }));
    if (!reread.ok) return notMade(reread.error);
    onClose();
    navigator.go("meeting", { id });
    setBusy(false);
  };
  // The engine drafts the email as a card before it answers, so the toast's promise holds.
  const offer = async () => {
    if (!sources.offerTimes || offering) return;
    setOffering(true);
    setProblem("");
    const offered = await attempt(
      sources.offerTimes({
        guests,
        blocks: picked.map((b) => ({ start: b.start.toISOString(), end: b.end.toISOString() })),
        duration_minutes: minutes,
        connection_id: account?.id,
        ...(decider && guests.includes(decider) ? { decides_for_group: decider } : {}),
      }),
    );
    if (offered.ok) {
      toast(
        `Atlas drafted the email offering ${listed(names)} those times. It waits in Needs you for your yes.`,
      );
      onClose();
    } else
      setProblem(
        offered.error instanceof Error ? offered.error.message : "Atlas couldn't draft the offer.",
      );
    setOffering(false);
  };
  const send = () => void book("pressed");

  const one = picked.length === 1 ? picked[0] : undefined;
  // One Escape closes it wherever focus is (Rule B, `OpenLayer`); a field being edited gives its
  // focus up first.
  return (
    <OpenLayer onClose={onClose}>
      <section
        aria-label="Find a time"
        className="mb-5 flex flex-col gap-4 rounded-[16px] bg-paper-2 p-4 shadow-(--shadow-line)"
      >
        <div className="flex items-center gap-3">
          <h2 className="m-0 flex-1 text-title font-medium">Find a time</h2>
          <Button variant="ghost" size="sm" onClick={onByHand}>
            Set the time by hand
          </Button>
          <Button variant="ghost" size="icon-sm" aria-label="Close" onClick={onClose}>
            <Icon name="x" size="s" />
          </Button>
        </div>

        {/* Who: picked from the Rolodex, or typed. */}
        <GuestsField
          people={people}
          guests={guests}
          nameOf={fullName}
          onAdd={add}
          onRemove={(g) => {
            setGuests(guests.filter((x) => x !== g));
            setPicked([]);
          }}
        />

        {/* How long, then the blocks. */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div role="group" aria-label="How long" className="flex gap-1">
            {LENGTHS.map((m) => (
              <button
                data-raw="chip"
                key={m}
                type="button"
                aria-pressed={minutes === m}
                onClick={() => {
                  setMinutes(m);
                  setPicked([]);
                }}
                className={cn(
                  "h-7 rounded-full px-3 text-meta tabular-nums",
                  minutes === m
                    ? "bg-ink text-paper-2"
                    : "text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:text-ink",
                )}
              >
                {m} min
              </button>
            ))}
          </div>
          <p className="m-0 text-meta text-ink-3">
            {ownRead === "failed"
              ? null
              : !guests.length
                ? "Your free times. Pick one, or up to three to offer."
                : !sources.freeTime
                  ? `Your free times. Atlas can't check ${listed(names)}'s calendar here yet.`
                  : !settled
                    ? `Your free times. Checking ${listed(names)}'s calendar…`
                    : !seen.length
                      ? `Your free times: Atlas can't see ${listed(unseenNames)}'s calendar.`
                      : `Your free times, clear of ${listed(seenNames)}'s calendar too.${unseen.length ? ` Atlas can't see ${listed(unseenNames)}'s calendar.` : ""}`}
          </p>
        </div>

        {/* Atlas's pick first, where the eye starts, then the week to choose from; arrows page it. */}
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          {pick ? (
            <p className="m-0 text-row leading-[1.55] text-ink">
              Atlas's pick: {dayName(pick.start)}, {clockAt(pick.start)}
              <span className="text-ink-3">
                {" "}
                · clear either side
                {seenNames.length
                  ? `, and ${listed(seenNames)} ${seenNames.length > 1 ? "are" : "is"} free`
                  : ""}
                {ownRead === "partial" ? ", from what Atlas could read" : ""}
              </span>
            </p>
          ) : ownRead === "failed" ? (
            <span />
          ) : (
            <p className="m-0 text-row leading-[1.55] text-ink-3">No free time this week.</p>
          )}
          <div className="flex items-center gap-2">
            <SayHint
              say={weekPhrases(
                pick && picked.length === 0 ? () => toggle(pick) : null,
                week < WEEKS_AHEAD ? () => setWeek(week + 1) : null,
              )}
            />
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Earlier week"
              disabled={week === 0}
              onClick={() => setWeek(week - 1)}
            >
              <Icon name="left" size="s" />
            </Button>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Later week"
              disabled={week >= WEEKS_AHEAD}
              onClick={() => setWeek(week + 1)}
            >
              <Icon name="right" size="s" />
            </Button>
          </div>
        </div>

        {ownRead === "partial" && (
          <p role="status" className="m-0 text-meta text-ink-2">
            Atlas read only part of your calendar, so a time shown free may clash. Check it before
            you send.
          </p>
        )}
        {own.isPending ? (
          <p className="m-0 py-3 text-meta text-ink-3">Reading your calendar…</p>
        ) : ownRead === "failed" ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 py-3">
            <p role="status" className="m-0 flex-1 text-meta text-ink-2">
              Atlas couldn't read your calendar, so it can't say when you're free. Set the time by
              hand, or try again.
            </p>
            <Button size="sm" disabled={own.isFetching} onClick={() => void own.refetch()}>
              Try again
            </Button>
          </div>
        ) : (
          <WeekPicker
            days={days}
            busy={drawn}
            minutes={minutes}
            picked={picked}
            pick={pick}
            onToggle={toggle}
            max={OFFER_MAX}
          />
        )}

        {/* What the pick does: one sends the invite, two or three go out as an offer. */}
        <div className="flex flex-col gap-2.5 border-t border-hair-2 pt-3">
          {picked.length === 0 ? null : (
            <>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <p className="m-0 flex-1 text-row leading-[1.55] text-ink">
                  {one
                    ? `${dayName(one.start)}, ${clockAt(one.start)} to ${clockAt(one.end)}`
                    : `${picked.length} times to offer`}
                  {names.length > 0 && <span className="text-ink-3"> · with {listed(names)}</span>}
                  {/* What rides on it: the guests' open deals (no book is known for a deal). */}
                  {openDeals > 0 && (
                    <span className="text-ink-3">
                      {" "}
                      · <b className="font-medium text-ink tabular-nums">{usd(openDeals)}</b> open
                    </span>
                  )}
                </p>
                {one && (
                  <input
                    aria-label="Title"
                    value={title}
                    placeholder={defaultTitle}
                    onChange={(e) => setTitle(e.target.value)}
                    className="h-8 w-[220px] rounded-inset bg-paper px-3 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-3 focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
                  />
                )}
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                {!one && guests.length > 1 && (
                  <label className="flex items-center gap-2 text-meta text-ink-2">
                    Who picks the time
                    <select
                      value={guests.includes(decider) ? decider : ""}
                      onChange={(event) => setDecider(event.target.value)}
                    >
                      <option value="">Everyone agrees</option>
                      {guests.map((g) => (
                        <option key={g} value={g}>
                          {fullName(g) ?? g}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <SendHint
                  one={!!one}
                  guests={guests.length}
                  onSend={send}
                  onSendSaid={() => void book("spoken")}
                  onOffer={sources.offerTimes ? () => void offer() : null}
                />
                {one ? (
                  <Button
                    keepWidth
                    variant="quiet"
                    size="sm"
                    disabled={busy || !account || !sources.createMeeting}
                    aria-busy={busy || undefined}
                    onClick={send}
                  >
                    {busy ? "Sending the invite" : "Send the invite"}
                  </Button>
                ) : (
                  <Button
                    variant="quiet"
                    size="sm"
                    disabled={!guests.length || offering || !sources.offerTimes}
                    aria-busy={offering || undefined}
                    onClick={() => void offer()}
                  >
                    {offering ? "Drafting the offer" : "Offer these times"}
                  </Button>
                )}
              </div>
              <p className="m-0 text-faint text-ink-3">
                {one
                  ? `With a ${account?.provider === "microsoft" ? "Teams" : "Meet"} link. Pick up to ${OFFER_MAX} to offer instead.`
                  : "Atlas drafts the offer for your yes."}
              </p>
            </>
          )}
          {problem && (
            <p role="alert" className="m-0 text-meta font-medium text-ink">
              {problem}
            </p>
          )}
        </div>
      </section>
    </OpenLayer>
  );
}

/** Over the week, each at once: "Take Atlas's pick" while nothing is picked, "Show next week" while
 * there is one to show. */
function weekPhrases(takePick: (() => void) | null, nextWeek: (() => void) | null): Sayable[] {
  return [
    ...(takePick
      ? [
          {
            words: "Take Atlas's pick",
            run: takePick,
            effect: "goes" as const,
            doing: "Taking Atlas's pick",
          },
        ]
      : []),
    ...(nextWeek
      ? [
          {
            words: "Show next week",
            run: nextWeek,
            effect: "goes" as const,
            doing: "Showing next week",
          },
        ]
      : []),
  ];
}

/** What the rep can say under the times picked. One time: "Send the invite", which said waits out
 * the phrase's Undo and books as spoken. Several, with guests: "Offer these times", which drafts at
 * once, private, the email waiting on Approvals for a yes. */
function SendHint({
  one,
  guests,
  onSend,
  onSendSaid,
  onOffer,
}: {
  one: boolean;
  guests: number;
  onSend: () => void;
  onSendSaid: () => void;
  onOffer: (() => void) | null;
}) {
  const say: Sayable[] = one
    ? [
        {
          words: "Send the invite",
          run: onSend,
          spoken: onSendSaid,
          effect: "sends",
          doing: "Sending the invite",
        },
      ]
    : guests && onOffer
      ? [
          {
            words: "Offer these times",
            run: onOffer,
            effect: "goes",
            doing: "Drafting the offer. It waits in Needs you",
          },
        ]
      : [];
  return (
    <SayHint
      className="flex-1"
      say={say}
      tail={!one && !guests ? <span>add who it's for to offer these times</span> : undefined}
    />
  );
}
