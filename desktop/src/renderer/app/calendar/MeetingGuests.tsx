// A meeting's guests past a few: one line of faces and names, with See all opening everyone.
import { Fragment, type ReactNode, useId, useState } from "react";
import { type Person, usePeople } from "../../api/people";
import { useRep } from "../../api/rep";
import { Drawer } from "../../components/drawer";
import { Button } from "../../components/ui/button";
import { useLinks } from "../shell/links";
import {
  countOf,
  type Guests,
  guestsOf,
  lineOf,
  type Me,
  ONE_BY_ONE,
  organizerOf,
  shownAs,
  type Who,
  whoOf,
} from "./meeting-people";
import { fmtAmount, initials } from "../rolodex";

const FACE =
  "grid flex-none place-items-center rounded-full bg-paper-3 text-[max(10px,0.6875rem)] text-ink-2";

/** The user as a guest list knows them, with `also` (the account a card acts for) as theirs. */
export function useMe(also?: string | null): Me {
  const rep = useRep().data;
  return {
    name: rep?.name ?? null,
    addresses: [...(rep?.addresses ?? []), ...(also ? [also] : [])],
  };
}

export function DealStakePill({ amount, currency }: { amount: number; currency?: string | null }) {
  return (
    <span className="inline-flex flex-none items-center gap-1.5 rounded-full bg-grow-soft px-2 py-0.5 text-faint text-ink tabular-nums shadow-[inset_0_0_0_1px_var(--color-grow-line)]">
      <span aria-hidden="true" className="inline-block size-[7px] flex-none rounded-full bg-grow" />
      <span className="font-medium text-ink tabular-nums">{fmtAmount(amount, currency)}</span>
      <span className="font-medium text-ink-2">Grow</span>
    </span>
  );
}

export function FewGuests({ guests }: { guests: Guests }) {
  const links = useLinks();
  const list = [...guests.known, ...guests.others];
  if (list.length === 0) return null;
  return (
    <ul aria-label="Guests" className="m-0 flex list-none flex-col gap-1.5 py-1.5 p-0">
      {list.map((w, i) => {
        const shown = shownAs(w);
        const address = w.person?.email;
        const link = address ? { to: "person" as const, id: address } : null;
        const deal = w.person?.profile?.openDeal;
        const leftOut = !!w.person?.profile?.flags?.doNotContact;
        const label = (
          <>
            <span data-content="" className="font-medium text-ink">
              {shown.name}
            </span>
            {shown.about && (
              <span data-content="" className="text-faint text-ink-3">
                {shown.about}
              </span>
            )}
          </>
        );
        return (
          <li
            key={`${i}:${w.name}`}
            className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-meta"
          >
            {link && links.leads(link) ? (
              <button
                data-raw="word"
                type="button"
                aria-label={shown.about ? `${shown.name}, ${shown.about}` : shown.name}
                onClick={() => links.follow(link)}
                className="inline-flex min-w-0 max-w-full flex-wrap items-baseline gap-x-1.5 rounded-[6px] text-left transition-colors hover:underline hover:decoration-hair hover:underline-offset-[3px]"
              >
                {label}
              </button>
            ) : (
              <span className="inline-flex min-w-0 max-w-full flex-wrap items-baseline gap-x-1.5">
                {label}
              </span>
            )}
            {deal?.amount != null && (
              <DealStakePill amount={deal.amount} currency={deal.currency} />
            )}
            {leftOut && (
              <span className="inline-flex flex-none items-center rounded-full bg-paper-3 px-2 py-0.5 text-faint text-ink-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
                Left out
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function ManyGuests({
  attendees,
  organizer,
  also,
  few = null,
  people: given,
}: {
  attendees: readonly string[];
  organizer?: string | null;
  also?: string | null;
  few?: ReactNode;
  people?: readonly Person[];
}) {
  const read = usePeople(given ? [] : organizer ? [...attendees, organizer] : attendees);
  const people = given ?? read.data?.people ?? [];
  const me = useMe(also);
  const guests = guestsOf(whoOf(attendees, people, me));
  if (countOf(guests) <= ONE_BY_ONE) return few;
  return <GuestLine guests={guests} organizer={organizerOf(organizer, people, me)} />;
}

export function GuestLine({ guests, organizer }: { guests: Guests; organizer: string | null }) {
  const [open, setOpen] = useState(false);
  const { named, others, count } = lineOf(guests);
  const faces = [...guests.known, ...guests.others].slice(0, 5);
  return (
    <div role="group" aria-label="Guests" className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <span aria-hidden="true" className="flex">
        {faces.map((w, i) => (
          <span
            key={`${i}:${w.name}`}
            className={`${FACE} size-[30px] ring-2 ring-paper-2 not-first:-ml-1.5`}
          >
            {initials(shownAs(w).name)}
          </span>
        ))}
      </span>
      <span className="text-ink-2">
        {named.map((name, i) => (
          <Fragment key={`${i}:${name}`}>
            {i > 0 && ", "}
            <b data-content="" className="font-medium text-ink">
              {name}
            </b>
          </Fragment>
        ))}
        {others > 0 && ` and ${others} ${others === 1 ? "other" : "others"}`}
      </span>
      <span className="text-meta text-ink-3">{count} people</span>
      {organizer && <span className="text-meta text-ink-3">organised by {organizer}</span>}
      <Button size="sm" onClick={() => setOpen(true)}>
        See all
      </Button>
      {open && <EveryoneInvited guests={guests} onClose={() => setOpen(false)} />}
    </div>
  );
}

function answersTo(w: Who, words: string): boolean {
  const shown = shownAs(w);
  return [shown.name, shown.about, w.name, w.address ?? ""].some((text) =>
    text.toLowerCase().includes(words),
  );
}

export function EveryoneInvited({ guests, onClose }: { guests: Guests; onClose: () => void }) {
  const [typed, setTyped] = useState("");
  const words = typed.trim().toLowerCase();
  const known = guests.known.filter((w) => answersTo(w, words));
  const others = guests.others.filter((w) => answersTo(w, words));
  return (
    <Drawer title={`${countOf(guests)} people invited`} onClose={onClose}>
      <input
        type="search"
        aria-label="Find someone"
        placeholder="Find someone"
        autoFocus
        value={typed}
        onChange={(event) => setTyped(event.target.value)}
        className="w-full flex-none rounded-inset border-0 bg-paper-3 px-3 py-2 text-meta text-ink outline-none placeholder:text-ink-3 focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
      />
      {known.length > 0 && (
        <GuestGroup label={`People you know (${known.length})`} who={known} onClose={onClose} />
      )}
      {others.length > 0 && (
        <GuestGroup label={`Others (${others.length})`} who={others} onClose={onClose} />
      )}
      {known.length + others.length === 0 && (
        <p role="status" className="m-0 text-meta text-ink-3">
          No one invited matches “{typed.trim()}”.
        </p>
      )}
    </Drawer>
  );
}

function GuestGroup({
  label,
  who,
  onClose,
}: {
  label: string;
  who: readonly Who[];
  onClose: () => void;
}) {
  const id = useId();
  const links = useLinks();
  return (
    <section className="flex flex-none flex-col gap-1.5">
      <h3 id={id} className="label m-0 text-ink-3">
        {label}
      </h3>
      <ul aria-labelledby={id} className="m-0 flex list-none flex-col p-0">
        {who.map((w, i) => {
          const address = w.person?.email;
          const link = address ? { to: "person" as const, id: address } : null;
          const row = <GuestRow w={w} />;
          return (
            <li key={`${i}:${w.name}`}>
              {link && links.leads(link) ? (
                <button
                  data-raw="row"
                  type="button"
                  onClick={() => {
                    onClose();
                    links.follow(link);
                  }}
                  className={`${ROW} w-full text-left [@media(hover:hover)]:hover:bg-paper-3`}
                >
                  {row}
                </button>
              ) : (
                <div className={ROW}>{row}</div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

const ROW = "flex items-center gap-2.5 rounded-[6px] px-1.5 py-[7px]";

function GuestRow({ w }: { w: Who }) {
  const shown = shownAs(w);
  return (
    <>
      <span aria-hidden="true" className={`${FACE} size-7`}>
        {initials(shown.name)}
      </span>
      <span className="flex min-w-0 flex-col">
        <b className="text-meta font-medium text-ink">{shown.name}</b>
        <span className="text-[max(10px,0.75rem)] text-ink-3 [overflow-wrap:anywhere]">
          {shown.about || (w.person ? "In People" : "")}
        </span>
      </span>
    </>
  );
}
