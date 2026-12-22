// A person shown as themselves: face, name, role and what waits between you; it opens their page.
import type { RolodexPageEntry } from "../../../api/rolodex-pages";
import { Money } from "../../../components/book-mark";
import { fmtAmount, initials, touchWords } from "../../rolodex";
import { PERSON } from "./board-words";
import { BoardTile, FaceFace, Monogram } from "./Tile";

/** What waits between them and the user, in the Rolodex's words; null for nothing. */
export function waitingWords(entry: Pick<RolodexPageEntry, "user_owes" | "waiting_on_user">) {
  if (entry.user_owes > 0) return PERSON.owe(entry.user_owes);
  if (entry.waiting_on_user) return PERSON.waiting;
  return null;
}

export const dealWords = (entry: Pick<RolodexPageEntry, "open_deal">) =>
  entry.open_deal ? fmtAmount(entry.open_deal.amount, entry.open_deal.currency) : null;

export const roleLine = (entry: Pick<RolodexPageEntry, "title" | "company_name">) =>
  [entry.title, entry.company_name].filter(Boolean).join(" · ") || null;

export function PersonTile({
  entry,
  now,
  zone,
  onOpen,
}: {
  entry: RolodexPageEntry;
  now: number;
  zone: string | undefined;
  onOpen: () => void;
}) {
  const waiting = waitingWords(entry);
  const deal = dealWords(entry);
  const role = roleLine(entry);
  // The last touch in the Rolodex's words. With no waiting words it is the foot, at rest (a
  // foot is never empty); else, with no role, it is the line under the name (a
  // name is never alone); only with both a role and waiting words is it the raised caption.
  const touch = touchWords(entry, now, zone);
  const footLeft = waiting ?? touch;
  const lineShown = role ?? (waiting ? touch : null);
  const touchAtRest = footLeft === touch || lineShown === touch;
  return (
    <BoardTile
      tile="person"
      face
      id={entry.path}
      label={entry.name}
      description={[role, touch, waiting, deal].filter(Boolean).join(", ")}
      {...(touchAtRest ? {} : { caption: touch })}
      onOpen={onOpen}
    >
      <FaceFace
        side
        mark={<Monogram letters={initials(entry.name)} />}
        name={entry.name}
        line={lineShown}
        footLeft={footLeft}
        footRight={deal ? <Money book="grow" figure={deal} /> : undefined}
      />
    </BoardTile>
  );
}
