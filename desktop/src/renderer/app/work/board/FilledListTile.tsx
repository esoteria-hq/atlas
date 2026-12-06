// A list Atlas fills, on Sales' `Lists` (FIX-SPEC-AREAS 4.2, A-R13): its name, the grid mark,
// `N rows` and its age, and as its peek each column Atlas fills with how full it is, the one it
// fills now saying `Filling in` in plum, never a light. It opens the list view in the page's place.
import type { ProspectListView } from "../../../../contract/generated";
import { Icon } from "../../../components/icon";
import { agoOf } from "../../../lib/time";
import { cn } from "../../../lib/utils";
import { LIST_VIEW, rowsWords } from "./board-words";
import { BoardTile, PeekFace } from "./Tile";

export function FilledListTile({
  list,
  now,
  onOpen,
}: {
  list: ProspectListView;
  now: number;
  onOpen: () => void;
}) {
  const rows = rowsWords(list.rows);
  const age = agoOf(list.created_at * 1000, new Date(now));
  const fills = list.columns.filter((column) => column.kind !== "given");
  const filling = fills.filter((column) => column.filling);
  return (
    <BoardTile
      tile="filled-list"
      id={list.id}
      label={`${list.name}, ${rows}`}
      description={
        filling.length > 0
          ? `${LIST_VIEW.filling} ${filling.map((c) => LIST_VIEW.columns[c.id]).join(", ")}`
          : undefined
      }
      caption={age}
      onOpen={onOpen}
    >
      <PeekFace
        title={list.name}
        meta={
          <>
            <Icon name="grid" size="xs" className="size-3.5" />
            <span className="tabular-nums">{rows}</span>
            <span>{age}</span>
          </>
        }
      >
        <span data-list-fills="" className="flex flex-col gap-1">
          {fills.map((column) => (
            <span key={column.id} className="flex min-w-0 justify-between gap-2">
              <span className="truncate">{LIST_VIEW.columns[column.id]}</span>
              <span
                data-working={column.filling || undefined}
                className={cn(
                  "flex-none tabular-nums",
                  column.filling ? "text-work" : "text-ink-3",
                )}
              >
                {column.filling ? LIST_VIEW.filling : LIST_VIEW.filled(column.filled, column.total)}
              </span>
            </span>
          ))}
        </span>
      </PeekFace>
    </BoardTile>
  );
}
