// A person shown as themselves (FIX-SPEC-AREAS 4.2): their face (the Rolodex's own initials in a
// ring), their name, their title and company as their Rolodex page has them, and a foot row: at the
// left what the Rolodex says is waiting (`You owe N`, its tab's own words, or who wrote last), else
// their last touch, at the right their open deal in the Rolodex's own money words, ink and tabular
// (A-R16: a deal is not a book's figure). It opens their page. The same tile draws a vendor, a
// person or a company, on Operations.
import type { RolodexPageEntry } from "../../../api/rolodex-pages";
import { fmtAmount, initials, touchWords } from "../../rolodex";
import { PERSON } from "./board-words";
import { BoardTile, FaceFace, Monogram } from "./Tile";

/** What waits between them and the user, in the Rolodex's words; null for nothing. */
export function waitingWords(entry: Pick<RolodexPageEntry, "user_owes" | "waiting_on_user">) {
  if (entry.user_owes > 0) return PERSON.owe(entry.user_owes);
  if (entry.waiting_on_user) return PERSON.waiting;
  return null;
}

/** A person's open deal as money words: "$48,000"; null for none. */
export const dealWords = (entry: Pick<RolodexPageEntry, "open_deal">) =>
  entry.open_deal ? fmtAmount(entry.open_deal.amount, entry.open_deal.currency) : null;

/** Their title and company, as their page has them: "VP Sales · Ramp". */
export const roleLine = (entry: Pick<RolodexPageEntry, "title" | "company_name">) =>
  [entry.title, entry.company_name].filter(Boolean).join(" · ") || null;

export function PersonTile({
  entry,
  now,
  line,
  onOpen,
}: {
  entry: RolodexPageEntry;
  now: number;
  /** Words under the name in place of the role (a deal's stage, when areas ask 8 sends it). */
  line?: string | null;
  onOpen: () => void;
}) {
  const waiting = waitingWords(entry);
  const deal = dealWords(entry);
  const role = line ?? roleLine(entry);
  // The last touch in the Rolodex's words. With no waiting words it is the foot, at rest (Fable's
  // end review: a foot is never empty); else, with no role, it is the line under the name (E-2:
  // never a name alone); only with both a role and waiting words is it the raised caption.
  const touch = touchWords(entry, now);
  const footLeft = waiting ?? touch;
  const lineShown = role ?? (waiting ? touch : null);
  const touchAtRest = footLeft === touch || lineShown === touch;
  return (
    <BoardTile
      tile="person"
      face
      id={entry.path}
      label={entry.name}
      // Nothing hover-only (V-R3): the last touch is said in the description whenever it is raised.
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
        footRight={deal ? <b className="font-medium text-ink tabular-nums">{deal}</b> : undefined}
      />
    </BoardTile>
  );
}
