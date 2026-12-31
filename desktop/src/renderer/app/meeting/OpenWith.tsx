// Before a call: what waits on the user with the person on it, what the user owes them, and what
// last passed, from their page and Needs you.
import { useRepZone } from "../../api/settings";
import { useNeeds } from "../../api/needs";
import { useRolodexPage } from "../../api/rolodex-pages";
import { Icon, type IconName } from "../../components/icon";
import { SectionLabel } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { dayStartIn } from "../../lib/time";
import { dayOf, firstNameOf, nameOf } from "../rolodex";
import { plainTouches } from "../person";
import { type Who, draftWords, needsAbout, themOf } from "../calendar";

const SHOWN = 3;
const ICON: Readonly<Record<string, IconName>> = { email: "mail", meeting: "cal", call: "phone" };

export function OpenWith({ who, now }: { who: readonly Who[]; now: number }) {
  const zone = useRepZone();
  const known = who.filter((w) => !w.you && !!w.person?.email);
  const person = known.length === 1 ? known[0]?.person : null;
  const page = useRolodexPage(person ? { handle: person.email } : null).data;
  const needs = useNeeds().items;
  const navigator = useNavigator();
  if (!person) return null;
  const them = themOf({
    names: [person.name ?? ""],
    handles: [person.email, ...(person.also ?? [])],
  });
  const drafts = needsAbout(needs, them);
  const touches = plainTouches(page?.sections ?? []).slice(0, SHOWN);
  const owed = (page?.owes ?? []).filter((each) => each.who === "user" && !each.lapsed);
  if (touches.length === 0 && owed.length === 0 && drafts.length === 0) return null;
  const first = firstNameOf(nameOf(person));
  const today = dayStartIn(now, zone);
  return (
    <section aria-label={`Open with ${first}`} className="flex flex-col gap-3">
      <SectionLabel>Open with {first}</SectionLabel>
      <ul className="m-0 flex list-none flex-col gap-3 p-0 text-body text-ink">
        {drafts.map((need) => {
          const { icon, title } = draftWords(need);
          return (
            <li key={need.key} className="flex items-center gap-3">
              <Icon name={icon} size="m" className="flex-none text-ink-2" />
              <span data-content="" className="min-w-0 flex-1 truncate">
                {title}
              </span>
              <Button
                size="sm"
                aria-label={`Review: ${title}`}
                onClick={() => navigator.go("approvals", { tab: need.part.card.id })}
              >
                Review
              </Button>
            </li>
          );
        })}
        {owed.map((each) => (
          <li key={each.what} className="flex items-baseline gap-3 font-medium">
            <Icon name="flag" size="m" className="relative top-[3px] flex-none text-ink-2" />
            <span data-content="">You owe: {each.what}</span>
          </li>
        ))}
        {touches.map((touch, i) => (
          <li key={`${i}:${touch.day}`} className="flex items-baseline gap-3">
            <Icon
              name={ICON[touch.kind ?? ""] ?? "chat"}
              size="m"
              className="relative top-[3px] flex-none text-ink-2"
            />
            <span data-content="" className="min-w-0 flex-1">
              {touch.words}
            </span>
            <span className="flex-none text-meta text-ink-3">{dayOf(touch.day, today, zone)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
