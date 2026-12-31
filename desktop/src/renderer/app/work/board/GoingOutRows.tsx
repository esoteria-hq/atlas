// Marketing's `Going out`: each card waiting on the user's yes before it publishes or sends, by
// date, as round 6 drew it. A card is here when the engine files it under marketing: started from
// Marketing's page, or acting in a marketing app (a Buffer post).
import { type ApprovalKind, KIND_FACTS } from "../../../../contract/generated";
import { type Need, needWords } from "../../../api/needs";
import { useNavigator } from "../../../store/nav";
import { HomeRow, HomeRows } from "../../home";
import { isAreaId } from "../areas";
import { NeedMark } from "../NeedMark";
import { SHELF } from "./board-words";
import { Panel, ShelfStop } from "./Shelf";

/** A thing's area as the engine sends it, read defensively; none when it sends none it knows. */
export function sentArea(thing: object): string | null {
  const area: unknown = Reflect.get(thing, "area");
  return isAreaId(area) ? area : null;
}

/** Whether a yes to a card of `kind` publishes or sends. */
function goesOut(kind: ApprovalKind): boolean {
  const facts = KIND_FACTS[kind];
  return facts.messagesSomeone || facts.launchesCampaign || facts.publishes;
}

/** The waiting cards that publish or send and that the engine files under `area`. */
export const goingOutOf = (
  needs: readonly Need[],
  area: string,
): Extract<Need, { from: "approval" }>[] =>
  needs.filter(
    (need): need is Extract<Need, { from: "approval" }> =>
      need.from === "approval" && goesOut(need.part.card.kind) && sentArea(need.part.card) === area,
  );

export function GoingOutRows({ going }: { going: readonly Need[] }) {
  const navigator = useNavigator();
  if (going.length === 0) return null;
  const open = (need: Need) =>
    need.from === "approval"
      ? navigator.go("approvals", { tab: need.part.card.id })
      : navigator.go("approvals", { id: need.work.id });
  return (
    <ShelfStop id="goingOut" label={SHELF.goingOut} count={going.length}>
      <Panel label={SHELF.goingOut} light="amber" className="work-wide p-1.5">
        <HomeRows>
          {going.map((need) => {
            const { title, short } = needWords(need);
            return (
              <HomeRow
                key={need.key}
                lead={<NeedMark need={need} />}
                title={short}
                label={title}
                onOpen={() => open(need)}
                listKey={`going:${need.key}`}
              />
            );
          })}
        </HomeRows>
      </Panel>
    </ShelfStop>
  );
}
