// A meeting standing on its day: a leaf at its hour, its bar as long as it lasts. Pressed, it
// rises where it stands and shows who is on it, what Atlas has for it, and Join.
import { type CSSProperties, useRef } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import type { Person } from "../../api/people";
import { Icon, type IconName } from "../../components/icon";
import { listKey } from "../../components/long-list";
import { inField } from "../../components/open-layer";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { useOwnHeight } from "../../lib/use-own-height";
import { cn } from "../../lib/utils";
import { Money } from "../../components/book-mark";
import { FaceStack, fmtAmount } from "../rolodex";
import {
  endOf,
  isOn,
  isOver,
  joinable,
  lengthOf,
  meetingName,
  startOf,
  timeOf,
  timeSpan,
} from "./calendar-words";
import { type DocKey, type DocRow, docsOf } from "./meeting-docs";
import { FewGuests, ManyGuests } from "./MeetingGuests";
import { type Guests, guestsOf, type Me, shownAs, whoOf } from "./meeting-people";
import type { Zone } from "../../lib/day-clock";
import type { Leaf } from "./day-lane";

/** A document Atlas is still writing. */
const writing = (doc: DocRow) => doc.state === "drafting" && "text-work";

export interface LeafMoves {
  toggle: (m: CalendarMeeting) => void;
  join: (m: CalendarMeeting) => void;
  open: (m: CalendarMeeting, doc?: DocKey) => void;
}

/** What every leaf on the lane is drawn from. */
export interface LeafWorld {
  now: number;
  zone: Zone;
  me: Me;
  people: readonly Person[];
  openId: string | null;
  next: CalendarMeeting | null;
  joined: ReadonlySet<string>;
  moves: LeafMoves;
}

const DOC: Readonly<Record<DocKey, { icon: IconName; word: string }>> = {
  brief: { icon: "doc", word: "Brief" },
  writeUp: { icon: "pen", word: "Write-up" },
  transcript: { icon: "list", word: "Transcript" },
};

const docWords = ({ key, state }: DocRow) =>
  state === "drafting" ? `Writing ${DOC[key].word.toLowerCase()}` : DOC[key].word;

/** Where a call is held, by its link's own address. */
const PLACES: readonly (readonly [RegExp, string])[] = [
  [/(^|\.)meet\.google\.com$/, "Google Meet"],
  [/(^|\.)zoom\.us$/, "Zoom"],
  [/(^|\.)teams\.(microsoft|live)\.com$/, "Teams"],
];
function placeOfCall(url: string | null | undefined): string | null {
  if (!url || !URL.canParse(url)) return null;
  const { hostname } = new URL(url);
  return PLACES.find(([host]) => host.test(hostname))?.[1] ?? "Call link";
}

/** The largest open deal among the guests: what the meeting is worth, at a glance. */
function stakeOf(guests: Guests) {
  return guests.known
    .map((w) => w.person?.profile?.openDeal)
    .filter((deal) => deal?.amount != null)
    .sort((a, b) => (b?.amount ?? 0) - (a?.amount ?? 0))[0];
}

export const namesOf = (guests: Guests): string[] =>
  [...guests.known, ...guests.others].map((w) => shownAs(w).name);

export function MeetingLeaf({
  m,
  place,
  world,
  onLit,
}: {
  m: CalendarMeeting;
  /** Where it stands on its day's hours; none for an all-day one, which stays in view. */
  place?: Leaf | undefined;
  world: LeafWorld;
  /** The pointer or the keyboard is on it, or has left. */
  onLit?: ((on: boolean) => void) | undefined;
}) {
  const { now, zone, me, people, moves } = world;
  const open = world.openId === m.id;
  const guests = guestsOf(whoOf(m.attendees, people, me));
  const names = namesOf(guests);
  const stake = stakeOf(guests);
  const call = placeOfCall(m.joinUrl);
  const joins = joinable(m, now, world.next, zone) && !world.joined.has(m.id);
  const leaf = useRef<HTMLElement>(null);
  const has = docsOf(m, now, zone).filter((doc) => doc.state !== "later");
  const words = useRef<HTMLDivElement>(null);
  // One that stands low on the day rises to fit.
  useOwnHeight(leaf, words, open);
  const on = isOn(m, now);
  const lasted = on
    ? (now - startOf(m, zone)) / (endOf(m, zone) - startOf(m, zone))
    : isOver(m, now, zone)
      ? 1
      : 0;
  const at: CSSProperties & Record<`--${string}`, string | number> = place
    ? {
        left: place.left,
        "--wide": `${place.width}px`,
        "--lasts": `${place.lasts}px`,
        "--row": place.row,
        "--lasted": lasted,
      }
    : {};
  return (
    <article
      ref={leaf}
      data-meeting-leaf={m.id}
      data-light="dawn"
      data-on-hours=""
      data-all-day={place ? undefined : ""}
      className={cn(
        "meeting-leaf",
        open && "is-open",
        isOver(m, now, zone) && "over",
        on && "on",
        m.flags?.declined && "declined",
      )}
      style={at}
      onPointerEnter={() => onLit?.(true)}
      onPointerLeave={() => onLit?.(false)}
      onFocus={() => onLit?.(true)}
      onBlur={() => onLit?.(false)}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open || event.defaultPrevented) return;
        const { target } = event;
        if (inField(target) || !(target instanceof Node) || !leaf.current?.contains(target)) return;
        event.preventDefault();
        moves.toggle(m);
        leaf.current.querySelector<HTMLElement>(".leaf-head")?.focus();
      }}
      {...listKey(m.id)}
    >
      {place && <span aria-hidden="true" data-light="dawn" className="leaf-bar" />}
      <div ref={words} className="leaf-words">
        <button
          type="button"
          data-raw="tile"
          className="leaf-head"
          aria-expanded={open}
          aria-description={!open && has.length > 0 ? has.map(docWords).join(", ") : undefined}
          onClick={() => moves.toggle(m)}
        >
          <span data-content="" className="leaf-time">
            {place
              ? open
                ? timeSpan(startOf(m, zone), endOf(m, zone), zone)
                : timeOf(m, zone)
              : timeOf(m, zone)}{" "}
            {place && <span className="leaf-length">{lengthOf(m)}</span>}
            {!open && <FaceStack names={names} most={2} className="leaf-near-faces" />}
            {call && (
              <span className="leaf-call" title={call}>
                {open ? call : <Icon name="headset" size="xs" />}
                {!open && <span className="sr-only">{call}</span>}
              </span>
            )}
          </span>
          <span data-content="" className="leaf-name">
            {m.flags?.offCalendar && <Icon name="mic" size="xs" className="mr-1 inline" />}
            {meetingName(m)}
          </span>
          {!open && (
            <span aria-hidden="true" className="leaf-foot">
              <FaceStack names={names} />
              {stake?.amount != null && (
                <Money book="grow" figure={fmtAmount(stake.amount, stake.currency)} />
              )}
              {!joins && <LeafDocs has={has} />}
            </span>
          )}
        </button>
        {!open && joins && (
          <span className="leaf-join">
            <Button
              variant={m.id === world.next?.id ? "primary" : "quiet"}
              size="sm"
              onClick={() => moves.join(m)}
            >
              Join
            </Button>
          </span>
        )}
        {open && <LeafInside m={m} guests={guests} world={world} />}
      </div>
    </article>
  );
}

/** What is written for it: the first in a word, the rest by their icon. */
function LeafDocs({ has }: { has: readonly DocRow[] }) {
  if (has.length === 0) return null;
  return (
    <span className="leaf-has">
      {has.map((doc, i) => (
        <span key={doc.key} data-light="lake" className="inline-flex items-center gap-1">
          <Icon name={DOC[doc.key].icon} size="xs" solid className="kind-ink" />
          <span className={cn(i > 0 && "sr-only", writing(doc))}>{docWords(doc)}</span>
        </span>
      ))}
    </span>
  );
}

function LeafInside({
  m,
  guests,
  world,
}: {
  m: CalendarMeeting;
  guests: Guests;
  world: LeafWorld;
}) {
  const { now, zone, people, moves } = world;
  const rows = docsOf(m, now, zone).filter(
    (doc) => doc.key === "brief" || isOver(m, now, zone) || doc.state !== "later",
  );
  // Neither a write-up nor a transcript is one fact: nothing came of a recording, and why.
  const after = rows.filter((doc) => doc.key !== "brief");
  const none = after.length > 0 && after.every((doc) => doc.state === "later") ? after[0] : null;
  const docs = none ? rows.filter((doc) => doc.key === "brief") : rows;
  return (
    <div className="leaf-inside">
      {m.flags?.offCalendar && <p className="m-0 text-meta text-ink-3">Not on your calendar</p>}
      <div className="text-meta empty:hidden">
        <ManyGuests
          attendees={m.attendees}
          organizer={m.organizer ?? null}
          people={people}
          few={<FewGuests guests={guests} />}
        />
      </div>
      {docs.length > 0 && (
        <div className="leaf-docs">
          {docs.map((doc) => (
            <button
              key={doc.key}
              type="button"
              data-raw="row"
              data-doc={doc.key}
              data-light={doc.state === "ready" ? "lake" : undefined}
              className={cn("doc-row", doc.state === "ready" && "is-ready")}
              disabled={doc.state === "later"}
              onClick={() => moves.open(m, doc.key)}
            >
              <Icon name={DOC[doc.key].icon} size="s" solid={doc.state === "ready"} />
              <span className="doc-name">{doc.name}</span>
              <span className={cn("doc-state", writing(doc))}>{doc.label}</span>
            </button>
          ))}
        </div>
      )}
      {none && <p className="m-0 text-meta text-ink-3">{none.label}</p>}
      <div className="leaf-keys">
        {joinable(m, now, world.next, zone) &&
          (world.joined.has(m.id) ? (
            <Chip>
              <Icon name="headset" size="xs" />
              In the call
            </Chip>
          ) : (
            <Button
              variant={m.id === world.next?.id ? "primary" : "quiet"}
              size="sm"
              onClick={() => moves.join(m)}
            >
              <Icon name="headset" size="xs" />
              Join
            </Button>
          ))}
        <Button size="sm" onClick={() => moves.open(m)}>
          Open the meeting <Icon name="right" size="xs" />
        </Button>
      </div>
    </div>
  );
}
