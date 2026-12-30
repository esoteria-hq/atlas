// Find a time: who, how long, then the free blocks to pick from, clear of everyone's calendars.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { Busy, FreeBusyRead, MeetingsRead } from "../../api/meetings";
import type { Person } from "../../api/people";
import { useMeetingsApi } from "../../api/live-meetings";
import { usd } from "../../api/worth";
import { Icon } from "../../components/icon";
import { Modal } from "../../components/modal";
import { type Sayable, SayHint } from "../../components/say";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import { toast } from "../../components/toast";
import type { CalendarAccount, DecisionBy } from "../../../contract/generated";
import { useRepZone } from "../../api/settings";
import { clockIn, dayOf, dayStart, type Zone } from "../../lib/day-clock";
import { dayName, type FreeBlock, freeDays, holdsTime, unnamedBusy } from "./free-blocks";
import { type Guest, GuestsField } from "./GuestsField";
import { bestBlock, type DayBusy, WeekPicker } from "./WeekPicker";
import { FIELD_LOOK } from "../../components/ui/field";
import { Segmented } from "../../components/ui/segmented";

const LENGTHS = [15, 30, 45, 60] as const;
const OFFER_MAX = 3;
const RANGE_MS = 35 * 864e5;
const WEEKS_AHEAD = 3;

const keyOf = (b: FreeBlock) => b.start.toISOString();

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
function weekStart(now: number, week: number, zone: Zone): number {
  if (week === 0) return now;
  const d = dayOf(now, zone);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7) + 7 * week);
  return dayStart(d, zone);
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
  const meetingsApi = useMeetingsApi();
  const navigator = useNavigator();
  const queries = useQueryClient();
  const [guests, setGuests] = useState<string[]>([]);
  const [decider, setDecider] = useState("");
  const [found, setFound] = useState<Record<string, string>>({});
  const [minutes, setMinutes] = useState<number>(30);
  const [picked, setPicked] = useState<FreeBlock[]>([]);
  const [week, setWeek] = useState(0);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [offering, setOffering] = useState(false);
  const [problem, setProblem] = useState("");
  const request = useRef(crypto.randomUUID());

  const zone = useRepZone();
  const from = dayStart(dayOf(now, zone), zone);
  const own = useQuery({
    queryKey: ["meetings", "find-time", from],
    queryFn: () => meetingsApi.meetings(from, from + RANGE_MS),
  });
  const theirs = useQuery({
    queryKey: ["free-time", from, guests, account?.id],
    queryFn: () => meetingsApi.freeTime?.(guests, from, from + RANGE_MS, account?.id) ?? null,
    enabled: !!meetingsApi.freeTime,
  });
  const busyRead = theirs.data ?? null;

  const ownRead = ownReadOf(own, busyRead);
  const byEmail = (email: string) => people.find((p) => p.email === email);
  const fullName = (g: string) => byEmail(g)?.name ?? found[g] ?? null;
  const nameOf = (g: string) => firstName(fullName(g), g);
  const names = guests.map(nameOf);
  const settled = !!meetingsApi.freeTime && !theirs.isPending;
  const seen = settled ? guests.filter((g) => busyRead?.guests[g]) : [];
  const unseen = settled ? guests.filter((g) => !busyRead?.guests[g]) : [];
  const seenNames = seen.map(nameOf);
  const unseenNames = unseen.map(nameOf);
  const timeHeld = (own.data?.meetings ?? []).filter(holdsTime);
  const ownMeetings: Busy[] = timeHeld.map((m) => ({ start: m.start, end: m.end }));
  const guestsBusy = guests.flatMap((g) => busyRead?.guests[g] ?? []);
  const allBusy: Busy[] = [...ownMeetings, ...(busyRead?.mine ?? []), ...guestsBusy];
  const weekFrom = weekStart(now, week, zone);
  const days = ownRead === "failed" ? [] : freeDays(now, minutes, allBusy, 5, weekFrom, zone);
  const drawn: DayBusy[] = [
    ...timeHeld.map((m) => ({ start: m.start, end: m.end, title: m.title || "Busy" })),
    ...unnamedBusy(busyRead?.mine ?? [], ownMeetings),
    ...guestsBusy,
  ];
  const pick = bestBlock(days, allBusy, now, zone);
  const biggestDeal = guests.reduce((n, g) => {
    const deal = byEmail(g)?.profile?.openDeal;
    return deal?.amount && (!deal.currency || deal.currency.toUpperCase() === "USD")
      ? Math.max(n, deal.amount)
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
  /** What the foot's key acts on: the times picked, else Atlas's. */
  const chosen: readonly FreeBlock[] = picked.length ? picked : pick ? [pick] : [];
  const toggle = (b: FreeBlock) =>
    setPicked((cur) =>
      cur.some((p) => keyOf(p) === keyOf(b))
        ? cur.filter((p) => keyOf(p) !== keyOf(b))
        : cur.length < OFFER_MAX
          ? [...cur, b].sort((x, y) => x.start.getTime() - y.start.getTime())
          : cur,
    );

  const book = async (by: DecisionBy) => {
    const block = chosen[0];
    if (!block || !meetingsApi.createMeeting || busy) return;
    setBusy(true);
    setProblem("");
    const notMade = (error: unknown) => {
      setProblem(error instanceof Error ? error.message : "Atlas couldn't create this meeting.");
      setBusy(false);
    };
    const made = await attempt(
      meetingsApi.createMeeting({
        title: title.trim() || defaultTitle,
        start: block.start.toISOString(),
        end: block.end.toISOString(),
        ...(account?.id !== undefined ? { connection_id: account.id } : {}),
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
  const offer = async () => {
    if (!meetingsApi.offerTimes || offering) return;
    setOffering(true);
    setProblem("");
    const offered = await attempt(
      meetingsApi.offerTimes({
        guests,
        blocks: picked.map((b) => ({ start: b.start.toISOString(), end: b.end.toISOString() })),
        duration_minutes: minutes,
        ...(account?.id !== undefined ? { connection_id: account.id } : {}),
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

  const one = chosen.length === 1 ? chosen[0] : undefined;
  // Atlas's own pick is only sent to someone: with no guest, it takes the user's press on a time.
  const settledOn = picked.length > 0 || guests.length > 0;
  return (
    <Modal
      title="Find a time"
      size="lg"
      dirty={guests.length > 0 || picked.length > 0}
      onClose={onClose}
      foot={
        <>
          <Button variant="ghost" className="mr-auto -ml-4" onClick={onByHand}>
            Set the time by hand
          </Button>
          {one ? (
            <Button
              variant="primary"
              disabled={busy || !settledOn || !account || !meetingsApi.createMeeting}
              aria-busy={busy || undefined}
              title={settledOn ? undefined : "Add who it's for first."}
              onClick={send}
            >
              {busy ? "Sending the invite" : `Send the invite, ${shortWhen(one, zone)}`}
            </Button>
          ) : chosen.length > 1 ? (
            <Button
              variant="primary"
              disabled={!guests.length || offering || !meetingsApi.offerTimes}
              aria-busy={offering || undefined}
              title={guests.length ? undefined : "Add who it's for first."}
              onClick={() => void offer()}
            >
              {offering ? "Drafting the offer" : "Offer these times"}
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-none flex-col gap-4">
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

        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Segmented
            label="How long"
            value={String(minutes)}
            options={LENGTHS.map((m) => ({ value: String(m), label: `${m} min` }))}
            onChange={(m) => {
              setMinutes(Number(m));
              setPicked([]);
            }}
          />
          <p className="m-0 text-meta text-ink-3">
            {ownRead === "failed"
              ? null
              : !guests.length
                ? "Your free times. Pick one, or up to three to offer."
                : !meetingsApi.freeTime
                  ? `Your free times. Atlas can't check ${listed(names)}'s calendar here yet.`
                  : !settled
                    ? `Your free times. Checking ${listed(names)}'s calendar…`
                    : !seen.length
                      ? `Your free times: Atlas can't see ${listed(unseenNames)}'s calendar.`
                      : `Your free times, clear of ${listed(seenNames)}'s calendar too.${unseen.length ? ` Atlas can't see ${listed(unseenNames)}'s calendar.` : ""}`}
          </p>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          {pick ? (
            <p className="m-0 text-meta text-ink-2">
              <span className="sr-only">
                Atlas's pick: {dayName(pick.start, zone)},{" "}
                {clockIn(pick.start.getTime(), zone)}{" "}
              </span>
              <span>
                Clear either side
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
          <div className="flex min-w-[380px] flex-1 items-center gap-2">
            <SayHint
              say={weekPhrases(
                pick && picked.length === 0 ? () => toggle(pick) : null,
                week < WEEKS_AHEAD ? () => setWeek(week + 1) : null,
              )}
            />
            <Button
              variant="ghost"
              size="icon-sm"
              className="ml-auto"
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
            zone={zone}
            busy={drawn}
            minutes={minutes}
            picked={picked}
            pick={pick}
            onToggle={toggle}
            max={OFFER_MAX}
          />
        )}

        <div className="flex flex-col gap-2.5 border-t border-hair-2 pt-3 empty:hidden">
          {!settledOn || chosen.length === 0 ? null : (
            <>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <p className="m-0 flex-1 text-row leading-[1.55] text-ink">
                  {one
                    ? `${dayName(one.start, zone)}, ${clockIn(one.start.getTime(), zone)} to ${clockIn(one.end.getTime(), zone)}`
                    : `${chosen.length} times to offer`}
                  {names.length > 0 && <span className="text-ink-3"> · with {listed(names)}</span>}
                  {biggestDeal > 0 && (
                    <span className="text-ink-3">
                      {" "}
                      · <b className="font-medium text-ink">{usd(biggestDeal)}</b> open
                    </span>
                  )}
                </p>
                {one && (
                  <input
                    aria-label="Title"
                    value={title}
                    placeholder={defaultTitle}
                    onChange={(e) => setTitle(e.target.value)}
                    className={`${FIELD_LOOK} h-8 w-[220px] px-3 text-meta`}
                  />
                )}
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                {!one && guests.length > 1 && (
                  <label className="flex items-center gap-2 text-meta text-ink-2">
                    Who picks the time
                    <Select
                      size="sm"
                      value={guests.includes(decider) ? decider : ""}
                      onChange={(event) => setDecider(event.target.value)}
                    >
                      <option value="">Everyone agrees</option>
                      {guests.map((g) => (
                        <option key={g} value={g}>
                          {fullName(g) ?? g}
                        </option>
                      ))}
                    </Select>
                  </label>
                )}
                <SendHint
                  picked={picked.length > 0}
                  one={!!one}
                  guests={guests.length}
                  onSend={send}
                  onSendSaid={() => void book("spoken")}
                  onOffer={meetingsApi.offerTimes ? () => void offer() : null}
                />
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
      </div>
    </Modal>
  );
}

/** A time as a key says it: "Mon 10 am". */
const shortWhen = (b: FreeBlock, zone: Zone) =>
  `${dayOf(b.start.getTime(), zone).toLocaleDateString("en-US", { weekday: "short" })} ${clockIn(b.start.getTime(), zone)}`;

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

function SendHint({
  picked,
  one,
  guests,
  onSend,
  onSendSaid,
  onOffer,
}: {
  /** The user has picked a time: until then the words that send aren't offered. */
  picked: boolean;
  one: boolean;
  guests: number;
  onSend: () => void;
  onSendSaid: () => void;
  onOffer: (() => void) | null;
}) {
  if (!picked) return null;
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
