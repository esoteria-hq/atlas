// The lane Plugins' three tabs share (components/walk.tsx) and what the hand does on it: a menu
// that names where the user is and takes them along, arrows that go down a column and across to the
// next, and things that glide to where they now stand when one is added, taken away or found.
import {
  type CSSProperties,
  type FocusEvent,
  type KeyboardEvent,
  PureComponent,
  type ReactNode,
  type RefObject,
  useRef,
} from "react";
import { createPortal } from "react-dom";
import { Button } from "../../components/ui/button";
import { Icon } from "../../components/icon";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { SearchField } from "../../components/ui/search-field";
import { useRovingList } from "../../components/use-roving-list";
import { Walk } from "../../components/walk";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { nextFrame } from "../../lib/timers";
import { useLaneHeight } from "../../lib/use-lane-height";
import { gutterOf, laneNow, slideLane, useLaneStop, walkToStop } from "../../lib/use-lane-stop";
import "./lane.css";

/** Brings the thing the keyboard is on whole into the lane, with a glance of the next. */
function followSideways(row: HTMLElement): void {
  if (document.documentElement.dataset.keyboard === undefined) return;
  const lane = row.closest<HTMLElement>("[data-walk-lane]");
  if (!lane) return;
  const view = lane.getBoundingClientRect();
  const box = row.getBoundingClientRect();
  const gutter = gutterOf(lane);
  const before = box.left - (view.left + gutter);
  const past = box.right - (view.right - gutter);
  if (before < 0) slideLane(lane, lane.scrollLeft + before);
  else if (past > 0) slideLane(lane, lane.scrollLeft + Math.min(past, before));
}

/** The thing beside `row` one way or the other: the nearest column, then the nearest height. */
function beside(list: HTMLElement, row: HTMLElement, way: 1 | -1): HTMLElement | undefined {
  const rows = [...list.querySelectorAll<HTMLElement>("[data-roving]")];
  const at = rows.indexOf(row);
  if (at < 0) return undefined;
  const from = row.getBoundingClientRect();
  const rest = (way === 1 ? rows.slice(at + 1) : rows.slice(0, at).reverse())
    .map((one) => ({ one, box: one.getBoundingClientRect() }))
    .filter(({ box }) => (way === 1 ? box.left >= from.right - 1 : box.right <= from.left + 1));
  const near = rest[0];
  if (!near) return undefined;
  return rest
    .filter(({ box }) => Math.abs(box.left - near.box.left) < 8)
    .sort((a, b) => Math.abs(a.box.top - from.top) - Math.abs(b.box.top - from.top))[0]?.one;
}

/** A tall card is two tiles and the gap between them (lane.css). */
const TALL_MOST = 516;
/** With nothing in rows beside it, it has the lane's height, as far as it reads well at. */
const GRAND_MOST = 780;

/** How much stands on a lane `height` tall: rows of 60 px or so, cards in one, two or three rows,
 * and what its cards leave out or take in (lane.css, teammates/portrait.css). */
function roomOf(measured: number | null) {
  // Unmeasured, a window of the usual height.
  const tall = measured === null ? 580 : measured;
  // What is round the rows (their group's name, the rule) takes less in a short window.
  const room = tall - (tall <= 430 ? 90 : 104);
  const lines = Math.max(2, Math.floor(room / (tall <= 430 ? 56 : 62)));
  const tiles = tall <= 430 ? 1 : tall < 900 ? 2 : 3;
  const said = [
    tall <= 330 && "short",
    tall <= 430 && "one",
    tall > 430 && tall <= 540 && "snug",
    tall >= 640 && "roomy",
    room >= 640 && "grand",
  ].filter(Boolean);
  const style: CSSProperties & Record<`--${string}`, number | string> = {
    "--lines": lines,
    "--tiles": tiles,
    "--chips": Math.max(1, Math.floor((room + 10) / 118)),
    "--tall": `${Math.min(TALL_MOST, room)}px`,
    "--grand": `${Math.min(GRAND_MOST, room)}px`,
  };
  return { style, "data-lane-room": said.join(" ") };
}

export function Lane({
  label,
  order,
  find = "",
  onStop,
  openAt = null,
  children,
}: {
  /** What the lane holds, for a screen reader. */
  label: string;
  /** What stands on it and in what order: when this changes, things glide to their new places. */
  order: string;
  /** The words it is narrowed to: new words start it from the left. */
  find?: string;
  /** The group the user has walked to. */
  onStop: (name: string) => void;
  /** The group it opens at. */
  openAt?: string | null;
  children: ReactNode;
}) {
  const ground = useRef<HTMLDivElement>(null);
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({
    fromRest: true,
    inPageOrder: true,
    typeSelect: true,
  });
  useLaneStop(ground, onStop, openAt);
  const [measure, height] = useLaneHeight();

  const onKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const way = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    const row = event.target;
    const plain = !event.metaKey && !event.ctrlKey && !event.altKey && !event.defaultPrevented;
    if (way && plain && row instanceof HTMLElement && row.matches("[data-roving]")) {
      event.preventDefault();
      beside(event.currentTarget, row, way)?.focus({ preventScroll: true });
      return;
    }
    onKeyDown(event);
  };
  const onRowFocus = (event: FocusEvent<HTMLDivElement>) => {
    onFocus(event);
    if (event.target instanceof HTMLElement && event.target.matches("[data-roving]"))
      followSideways(event.target);
  };
  return (
    <Walk label={label} className="plugins-lane">
      <Settles ground={ground} order={order} find={find}>
        <div
          ref={(node) => {
            ground.current = node;
            measure(node);
            const leave = ref(node);
            return () => {
              ground.current = null;
              leave?.();
            };
          }}
          {...roomOf(height)}
          onKeyDown={onKey}
          onFocus={onRowFocus}
          className="flex min-h-0 flex-none gap-10"
        >
          {children}
        </div>
      </Settles>
    </Walk>
  );
}

const GLIDE_MS = 280;
const EASE = "cubic-bezier(0.23, 1, 0.32, 1)";

interface Settling {
  ground: RefObject<HTMLDivElement | null>;
  order: string;
  find: string;
  children: ReactNode;
}

type Places = ReadonlyMap<string, DOMRect>;

const placesIn = (ground: HTMLElement): Map<string, DOMRect> =>
  new Map(
    [...ground.querySelectorAll<HTMLElement>("[data-place]")].map((one) => [
      one.dataset.place ?? "",
      one.getBoundingClientRect(),
    ]),
  );

/** Keeps what the user is looking at where it is when something joins or leaves the lane before
 * it, and glides the rest to their new places. A class, since only one reads the page in the
 * moment before it changes. */
// eslint-disable-next-line react/prefer-function-component -- getSnapshotBeforeUpdate has no hook
class Settles extends PureComponent<Settling> {
  override getSnapshotBeforeUpdate(before: Readonly<Settling>): Places | null {
    const ground = this.props.ground.current;
    return ground && before.order !== this.props.order ? placesIn(ground) : null;
  }

  override componentDidUpdate(before: Readonly<Settling>, _state: unknown, was: Places | null) {
    const ground = this.props.ground.current;
    const lane = ground?.closest<HTMLElement>("[data-walk-lane]");
    if (!was || !ground || !lane) return;
    if (before.find !== this.props.find) lane.scrollLeft = 0;
    else if (lane.scrollLeft > 4) {
      const now = placesIn(ground);
      const { left } = lane.getBoundingClientRect();
      const seen = [...was].find(([key, box]) => box.left >= left && now.has(key));
      const at = seen && now.get(seen[0]);
      if (seen && at) lane.scrollLeft += at.left - seen[1].left;
    }
    settle(ground, was, lane.getBoundingClientRect());
  }

  override render() {
    return this.props.children;
  }
}

function settle(ground: HTMLElement, was: Places, view: DOMRect): void {
  if (prefersReducedMotion()) return;
  for (const one of ground.querySelectorAll<HTMLElement>("[data-place]")) {
    if (typeof one.animate !== "function") return;
    const to = one.getBoundingClientRect();
    if (to.right < view.left || to.left > view.right) continue;
    const from = was.get(one.dataset.place ?? "");
    const dx = from ? from.left - to.left : 0;
    const dy = from ? from.top - to.top : 0;
    if (from && Math.abs(dx) < 1 && Math.abs(dy) < 1) continue;
    // From off the window it only appears: a thing crossing the whole page says nothing.
    const near = from && from.right > view.left && from.left < view.right;
    one.animate(
      near
        ? [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }]
        : [
            { opacity: 0, transform: "scale(0.96)" },
            { opacity: 1, transform: "none" },
          ],
      { duration: GLIDE_MS, easing: EASE },
    );
  }
}

/** More groups than the rule can name are also in a menu, which says where the user is. */
const NAMED_MOST = 4;

interface LaneStop {
  name: string;
  /** How many of its things Find has left. */
  count?: number;
}

/** What stands at the right of Plugins' tabs: the way to a group by its name, and Find. They keep
 * their place while Find narrows the lane; a group with nothing left clears it. */
export function LaneHead({
  slot,
  find,
  onFind,
  onEnter,
  searchLabel,
  formAnchor,
  menuLabel,
  stops,
  at,
  onPick,
}: {
  /** Where on the page's one row it is drawn. */
  slot: HTMLElement | null;
  find: string;
  onFind: (find: string) => void;
  /** Return in Find. */
  onEnter?: () => void;
  searchLabel: string;
  formAnchor?: string;
  menuLabel: string;
  stops: readonly LaneStop[];
  at: string | null;
  onPick: (name: string) => void;
}) {
  if (!slot) return null;
  const left = stops.filter((stop) => stop.count !== 0);
  const current = (left.find((stop) => stop.name === at) ?? left[0] ?? stops[0])?.name ?? "";
  const go = (name: string) => {
    onPick(name);
    if (left.some((stop) => stop.name === name)) return walkToStop(name, { asked: true });
    onFind("");
    nextFrame(() => walkToStop(name, { asked: true }));
  };
  return createPortal(
    <>
      {stops.length > NAMED_MOST && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button aria-label={`${menuLabel}: ${current}`}>
              {/* It moves along the lane and hides nothing, so it says so; where the lane stands is
                  under it already. */}
              {menuLabel}
              <Icon name="down" size="xs" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="max-h-[60vh] overflow-y-auto">
            <DropdownMenuRadioGroup value={current} onValueChange={go}>
              {stops.map((stop) => (
                <DropdownMenuRadioItem key={stop.name} value={stop.name}>
                  <span>
                    {stop.name}
                    {stop.count !== undefined && (
                      <>
                        {" "}
                        <span className="text-ink-3">{stop.count}</span>
                      </>
                    )}
                  </span>
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>
      )}
      <SearchField
        value={find}
        onValue={onFind}
        {...(onEnter ? { onSubmit: onEnter } : {})}
        placeholder="Find"
        label={searchLabel}
        {...(formAnchor ? { formAnchor } : {})}
        type="search"
        search={false}
        className="w-[200px]"
        end={
          find.trim() ? (
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label="Clear search"
              onClick={() => onFind("")}
            >
              <Icon name="x" size="xs" />
            </Button>
          ) : undefined
        }
      />
    </>,
    slot,
  );
}

/** Return in Find goes to the first thing found, as ArrowDown does. */
export function toFirstFound(): void {
  laneNow()?.querySelector<HTMLElement>("[data-roving]")?.focus({ preventScroll: true });
}
