// A person or a company on an area's board: People's own card, with the same state in the same
// words and the same keys, so someone looks one way wherever they stand.
import type { CalendarMeeting } from "../../../api/meetings";
import { useNeeds } from "../../../api/needs";
import type { RolodexPageEntry } from "../../../api/rolodex-pages";
import { useNavigator } from "../../../store/nav";
import {
  draftWords,
  entryThem,
  meetingsWith,
  needsAbout,
  nextOf,
  useMeetingsAround,
} from "../../calendar";
import { useOpenPage } from "../../rolodex";
import { type NextWith, PageCard } from "../../shared-cards";
import { askInBackground, useBackground } from "../../session";
import { PERSON } from "./board-words";

/** Draws each of a shelf's people: what is next with them is read once for the shelf. */
export function usePersonTile(now: number, zone: string | undefined, any: boolean) {
  const navigator = useNavigator();
  const background = useBackground();
  const open = useOpenPage();
  const needs = useNeeds().items;
  const meetings = useMeetingsAround(now, any);
  const nextWith = (entry: RolodexPageEntry): NextWith => {
    if (entry.kind !== "person") return { draft: null, meeting: null };
    const them = entryThem(entry);
    const [draft] = needsAbout(needs, them);
    return {
      draft: draft ? { ...draftWords(draft), card: draft.part.card.id } : null,
      meeting: nextOf(meetingsWith(meetings, them), now, zone),
    };
  };
  const moves = {
    review: (card: string) => navigator.go("approvals", { tab: card }),
    openMeeting: (m: CalendarMeeting) => navigator.go("meeting", { id: m.id }),
    open: (entry: RolodexPageEntry) => open(entry.path),
    ask: (entry: RolodexPageEntry, what: string) =>
      askInBackground(background, PERSON.ask(what, entry.name, entry.path), PERSON.asked),
  };
  return function PersonTile(entry: RolodexPageEntry) {
    return (
      <li key={entry.path} data-board-tile="person" className="flex min-h-0 min-w-0">
        <PageCard
          entry={entry}
          now={now}
          clock={now}
          zone={zone}
          saysKind={false}
          next={nextWith(entry)}
          moves={moves}
          onOpen={() => open(entry.path)}
        />
      </li>
    );
  };
}
