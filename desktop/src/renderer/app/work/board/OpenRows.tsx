// The two shelves that stay rows: Marketing's `Going out` and Operations' `Open`.
import { type Need, needWords } from "../../../api/needs";
import { useNavigator } from "../../../store/nav";
import { HomeRow, HomeRows } from "../../home";
import { isAreaId } from "../areas";
import { openLine, SHELF, type Whose } from "./board-words";
import { RowShelf } from "./Shelf";

/** A thing's area as the engine sends it, read defensively; null when none. */
export function sentArea(thing: object): string | null {
  const area: unknown = Reflect.get(thing, "area");
  return isAreaId(area) ? area : null;
}

export const goingOutOf = (needs: readonly Need[], area: string) =>
  needs.filter((need) => need.from === "approval" && sentArea(need.part.card) === area);

export interface OpenItem {
  id: string;
  what: string;
  whose: Whose;
  who?: string | null;
  /** When Atlas looks again, in the user's words ("tomorrow", "Friday"). */
  look_again: string;
  mine?: boolean;
  belongs_to?: { kind: "session" | "person" | "meeting"; id: string } | null;
}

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
