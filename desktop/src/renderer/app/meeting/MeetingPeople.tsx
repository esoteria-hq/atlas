// Who is on a meeting (old Atlas apps/desktop/src/renderer/views/atlas/MeetingScreen.tsx `WhoFace`):
// R98, one plain row each, never a chip: initials at 28 px, the name, and what their record says
// they are in the third ink, 44 px, no outline; raised by the keyboard and tinted under the
// pointer as every row is. Someone the Rolodex has opens the page holding their address (Return or
// a click); someone it hasn't is a row that is not a link (engine ask 29 would carry the page id).
// The user is themselves, "(you)". An invite with nobody on it still shows the user. Past three,
// the rest fold under one row, `2 more`, that opens them in place.
import { useState } from "react";
import { useLinks } from "../shell/links";
import { firstNameOf, initials } from "../rolodex";
import { EveryoneInvited, guestsOf, ONE_BY_ONE, shownAs, type Who } from "../calendar";
import { FoldRow, HomeRow, HomeRows } from "../home";
import { useRovingList } from "../../components/use-roving-list";

/** How many people show before the rest fold. */
export const PEOPLE_SHOWN = 3;

export function MeetingPeople({ who, me }: { who: readonly Who[]; me: string | null }) {
  const links = useLinks();
  const [all, setAll] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ fromRest: true });
  const faces: readonly Who[] =
    who.length > 0 || !me ? who : [{ name: me, you: true, person: null, address: null }];
  if (faces.length === 0) return null;
  // Past six (issue 54), the people Atlas knows lead, never the user, and the fold opens everyone
  // invited in its drawer, where someone can be found.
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
      className="-mt-1"
    >
      <HomeRows>
        {shown.map((w, i) => {
          const shownName = shownAs(w);
          const name = w.you && me ? me : shownName.name;
          // Their Rolodex page is the one holding their address (rolodex.page by handle).
          const address = w.person?.email;
          const link = address && !w.you ? { to: "person" as const, id: address } : null;
          // Someone with no Rolodex page, known only by an address, prints it whole as given
          // (D5): plain text, never `priya acme.com`, and no row the arrows land on.
          const bare = !w.you && !w.person && !!w.address;
          const title = w.you
            ? `${firstNameOf(name)} (you)`
            : bare && w.address
              ? w.address
              : shownName.name;
          const about = w.you || bare ? "" : shownName.about;
          const face = (
            <span
              aria-hidden="true"
              className="grid size-7 flex-none place-items-center rounded-full bg-paper-3 text-[max(10px,0.6875rem)] text-ink-2"
            >
              {initials(name)}
            </span>
          );
          // A guest's name or address and what their record says are content (R133).
          const words = (
            <>
              <span data-content="">{title}</span>
              {about && (
                <span data-content="" className="ml-2 text-meta font-normal text-ink-3">
                  {about}
                </span>
              )}
            </>
          );
          return link && links.leads(link) ? (
            <HomeRow
              key={`${i}:${w.name}`}
              lead={face}
              title={words}
              label={about ? `${title}, ${about}` : title}
              onOpen={() => links.follow(link)}
            />
          ) : (
            <li key={`${i}:${w.name}`} data-person-row="">
              <div className="flex min-h-11 items-center gap-3 px-3">
                {face}
                <span className="fade-end min-w-0 flex-1 leading-5 font-medium text-ink">
                  {words}
                </span>
              </div>
            </li>
          );
        })}
        {folded &&
          (many ? (
            <FoldRow
              words={`${ordered.length - PEOPLE_SHOWN} more`}
              label={`See all ${ordered.length} people invited`}
              onOpen={() => setDrawer(true)}
            />
          ) : (
            <FoldRow
              words={`${ordered.length - PEOPLE_SHOWN} more`}
              expanded={false}
              onOpen={() => setAll(true)}
            />
          ))}
      </HomeRows>
      {drawer && <EveryoneInvited guests={guests} onClose={() => setDrawer(false)} />}
    </div>
  );
}
