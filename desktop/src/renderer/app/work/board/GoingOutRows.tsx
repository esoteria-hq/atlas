// The two shelves that stay rows (FIX-SPEC-AREAS 6): Marketing's `Going out`, each a card waiting on
// the user's yes before it publishes or sends, by date; and Operations' `Open`, each open item with
// whose move it is and when Atlas looks again, the user's own promises first. Round 6 built both
// (Marketing's and Operations' own); they move here unchanged. Neither is fed today: `Going out` waits on
// the engine filing cards under marketing (areas ask 1, V29), `Open` on `open_item.list` (areas ask
// 5, V33). Each is drawn only when its read answers (RULINGS-AREAS S-5).
import { type Need, needWords } from "../../../api/needs";
import { useNavigator } from "../../../store/nav";
import { HomeRow, HomeRows } from "../../home";
import { isAreaId } from "../areas";
import { openLine, SHELF, type Whose } from "./board-words";
import { RowShelf } from "./Shelf";

/** A thing's area as the engine sends it, read defensively; none when it sends none it knows. */
export function sentArea(thing: object): string | null {
  const area: unknown = Reflect.get(thing, "area");
  return isAreaId(area) ? area : null;
}

/** The waiting cards that publish or send and that the engine files under `area`. */
export const goingOutOf = (needs: readonly Need[], area: string) =>
  needs.filter((need) => need.from === "approval" && sentArea(need.part.card) === area);

/** One open item as `open_item.list` is asked to return it (areas ask 5). */
export interface OpenItem {
  id: string;
  what: string;
  whose: Whose;
  who?: string | null;
  /** When Atlas looks again, in the user's words ("tomorrow", "Friday"). */
  look_again: string;
  /** The user's own promise. */
  mine?: boolean;
  /** What it belongs to, to open on Return. */
  belongs_to?: { kind: "session" | "person" | "meeting"; id: string } | null;
}

/** The user's own promises first, else in the engine's order. */
export const openOrder = (items: readonly OpenItem[]) =>
  [...items].sort((a, b) => Number(!!b.mine) - Number(!!a.mine));

export function GoingOutRows({ going }: { going: readonly Need[] }) {
  const navigator = useNavigator();
  if (going.length === 0) return null;
  return (
    <RowShelf id="goingOut" label={SHELF.goingOut} count={going.length}>
      <HomeRows>
        {going.map((need) => {
          const { title } = needWords(need);
          return (
            <HomeRow
              key={need.key}
              icon="marketing"
              title={title}
              label={title}
              onOpen={() => navigator.go("approvals", { id: need.key })}
              listKey={`going:${need.key}`}
            />
          );
        })}
      </HomeRows>
    </RowShelf>
  );
}

export function OpenRows({ items }: { items: readonly OpenItem[] }) {
  const navigator = useNavigator();
  if (items.length === 0) return null;
  return (
    <RowShelf id="open" label={SHELF.open}>
      <HomeRows>
        {items.map((item) => {
          const line = openLine(item.whose, item.who, item.look_again);
          const to = item.belongs_to;
          return (
            <HomeRow
              key={item.id}
              title={item.what}
              line={line}
              label={item.what}
              description={line}
              onOpen={() => {
                if (to) navigator.go(to.kind, { id: to.id });
              }}
              listKey={`open:${item.id}`}
            />
          );
        })}
      </HomeRows>
    </RowShelf>
  );
}
