// Who is on a meeting, one under the other beside its papers, linking to People where Atlas knows
// them.
import { useState } from "react";
import { useLinks } from "../shell/links";
import { firstNameOf, initials } from "../rolodex";
import {
  DealStakePill,
  EveryoneInvited,
  guestsOf,
  ONE_BY_ONE,
  relationshipOf,
  shownAs,
  type Who,
} from "../calendar";
import { SectionLabel } from "../../components/page";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";

export const PEOPLE_SHOWN = 3;

export function MeetingPeople({ who, me }: { who: readonly Who[]; me: string | null }) {
  const links = useLinks();
  const [all, setAll] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({
    fromRest: true,
    columns: true,
  });
  const faces: readonly Who[] =
    who.length > 0 || !me ? who : [{ name: me, you: true, person: null, address: null }];
  if (faces.length === 0) return null;
  const guests = guestsOf(who);
  const many = who.length > ONE_BY_ONE;
  const ordered = many ? [...guests.known, ...guests.others] : faces;
  const folded = !all && ordered.length > PEOPLE_SHOWN;
  const shown = folded ? ordered.slice(0, PEOPLE_SHOWN) : ordered;
  return (
    <div
      ref={ref}
      role="group"
      aria-label="Guests"
      onKeyDown={onKeyDown}
      onFocus={onFocus}
      className="flex flex-col gap-2.5"
    >
      <SectionLabel>{ordered.length === 1 ? "With" : `With · ${ordered.length}`}</SectionLabel>
      <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
        {shown.map((w, i) => {
          const shownName = shownAs(w);
          const name = w.you && me ? me : shownName.name;
          const address = w.person?.email;
          const link = address && !w.you ? { to: "person" as const, id: address } : null;
          const bare = !w.you && !w.person && !!w.address;
          const title = w.you
            ? `${firstNameOf(name)} (you)`
            : bare && w.address
              ? w.address
              : shownName.name;
          const role = !w.you && w.person ? relationshipOf(w.person) : null;
          const about = w.you || bare ? "" : [shownName.about, role].filter(Boolean).join(" · ");
          const deal = !w.you ? w.person?.profile?.openDeal : undefined;
          const leftOut = !w.you && !!w.person?.profile?.flags?.doNotContact;
          const face = (
            <span
              aria-hidden="true"
              className="grid size-8 flex-none place-items-center rounded-full bg-paper-3 text-label font-medium text-ink-2"
            >
              {initials(name)}
            </span>
          );
          const words = (
            <span className="flex min-w-0 flex-col">
              <span data-content="" className="text-body leading-5 font-medium text-ink">
                {title}
              </span>
              {about && (
                <span data-content="" className="text-faint leading-5 font-normal text-ink-3">
                  {about}
                </span>
              )}
            </span>
          );
          return (
            <li
              key={`${i}:${w.name}`}
              data-person-row=""
              className="flex min-w-0 max-w-full flex-col items-start gap-1"
            >
              {link && links.leads(link) ? (
                <button
                  {...ROVING_ROW}
                  data-raw="word"
                  type="button"
                  aria-label={about ? `${title}, ${about}` : title}
                  onClick={() => links.follow(link)}
                  className="inline-flex max-w-full items-center gap-2 rounded-[6px] py-0.5 text-left transition-colors hover:underline hover:decoration-hair hover:underline-offset-[3px]"
                >
                  {face}
                  {words}
                </button>
              ) : (
                <div className="inline-flex max-w-full items-center gap-2 py-0.5">
                  {face}
                  {words}
                </div>
              )}
              {deal?.amount != null && (
                <span className="ml-10 inline-flex">
                  <DealStakePill amount={deal.amount} currency={deal.currency} />
                </span>
              )}
              {leftOut && (
                <span className="ml-10 inline-flex flex-none items-center rounded-full bg-paper-3 px-2 py-0.5 text-faint text-ink-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
                  Left out
                </span>
              )}
            </li>
          );
        })}
        {folded && (
          <li data-person-row="" data-fold-row="">
            {many ? (
              <button
                {...ROVING_ROW}
                data-raw="word"
                type="button"
                aria-label={`See all ${ordered.length} people invited`}
                onClick={() => setDrawer(true)}
                className="inline-flex items-center rounded-[6px] px-1 py-0.5 text-meta text-ink-3 transition-colors hover:bg-paper hover:text-ink"
              >
                +{ordered.length - PEOPLE_SHOWN} more
              </button>
            ) : (
              <button
                {...ROVING_ROW}
                data-raw="word"
                type="button"
                aria-expanded={false}
                onClick={() => setAll(true)}
                className="inline-flex items-center rounded-[6px] px-1 py-0.5 text-meta text-ink-3 transition-colors hover:bg-paper hover:text-ink"
              >
                +{ordered.length - PEOPLE_SHOWN} more
              </button>
            )}
          </li>
        )}
      </ul>
      {drawer && <EveryoneInvited guests={guests} onClose={() => setDrawer(false)} />}
    </div>
  );
}
