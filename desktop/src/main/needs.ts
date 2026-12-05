// What needs the user, outside Atlas's window: the menu bar's menu and an everyday card's notice
// keys. Main never decides a card itself: the window carries out each yes or Not now.
import type { MenuItemConstructorOptions } from "electron";
import type { NotificationTarget } from "../contract/generated";
import {
  MENU_ITEMS,
  menuTitle,
  type NeedsAct,
  type NeedsMenuItem,
  NO_NEEDS,
  type NeedsSummary,
} from "../shared/needs-summary";

export interface NeedsPorts {
  /** Sends the decision to the main window, which carries it out at once. */
  act(act: NeedsAct): void;
  openCard(card: string): void;
  openTarget(target: NotificationTarget): void;
  openNeedsYou(): void;
}

/** How long a new card's notice waits for the window's list to place it, Now or later. */
const PLACE_MS = 8_000;

/** The list as the window last handed it over, for Compose's "what needs me?" (compose/). */
let latest: NeedsSummary = NO_NEEDS;
export const currentNeeds = (): NeedsSummary => latest;

export type NeedsKeys = { press(index: number): void } & (
  { title: string | null; words: [] } | { title: string; words: [string, string] }
);

export function createNeeds(ports: NeedsPorts) {
  let summary: NeedsSummary = NO_NEEDS;
  const listeners = new Set<() => void>();
  const placing = new Set<() => void>();
  const rang = new Set<string>();

  const changed = () => {
    for (const listener of listeners) listener();
  };
  const decide = (item: NeedsMenuItem, verb: NeedsAct["verb"]) => {
    if (item.cardId && item.contentRevision !== null)
      ports.act({ cardId: item.cardId, contentRevision: item.contentRevision, verb });
  };

  return {
    set(next: NeedsSummary) {
      summary = next;
      latest = next;
      for (const settle of placing) settle();
      changed();
    },
    now: () => summary,
    onChange(listener: () => void): () => void {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    menu: () => needsMenu({ summary, ports, decide }),
    /** Whether a card's notice rings: only a card under Now, and of a card group only the first; a
     * card the window hasn't placed yet waits briefly for its next list. */
    async rings(cardId: string | null | undefined): Promise<boolean> {
      if (!cardId) return false;
      const yes = await placedNow(cardId);
      const group = summary.together?.find((ids) => ids.includes(cardId)) ?? [];
      if (yes && group.some((other) => other !== cardId && rang.has(other))) return false;
      if (yes) rang.add(cardId);
      return yes;
    },
    /** The heading and buttons share the exact snapshot their decision will submit. A card of a
     * group has no keys: its notice says the group's line and opens it. */
    keysFor(cardId: string | null | undefined): NeedsKeys {
      const item = cardId ? summary.items.find((each) => each.cardId === cardId) : undefined;
      if (!item?.yesWord) {
        const group = cardId ? summary.together?.find((ids) => ids.includes(cardId)) : undefined;
        const line = group
          ? summary.items.find((each) => "card" in each.open && group.includes(each.open.card))
          : undefined;
        return { title: line?.title ?? null, words: [], press: () => undefined };
      }
      return {
        title: item.title,
        // Title case, as notification buttons are (HIG).
        words: [item.yesWord, "Not Now"],
        press: (index) => {
          if (index === 0 || index === 1) decide(item, index === 0 ? "approve" : "not_now");
        },
      };
    },
  };

  async function placedNow(cardId: string): Promise<boolean> {
    const placed = () =>
      summary.ringing.includes(cardId) ? true : summary.quiet.includes(cardId) ? false : null;
    const first = placed();
    if (first !== null) return first;
    await new Promise<void>((settle) => {
      const done = () => {
        if (placed() === null) return;
        clearTimeout(timer);
        placing.delete(done);
        settle();
      };
      const timer = setTimeout(() => {
        placing.delete(done);
        settle();
      }, PLACE_MS);
      placing.add(done);
    });
    return placed() ?? false;
  }
}

export type Needs = ReturnType<typeof createNeeds>;

function needsMenu({
  summary,
  ports,
  decide,
}: {
  summary: NeedsSummary;
  ports: NeedsPorts;
  decide: (item: NeedsMenuItem, verb: NeedsAct["verb"]) => void;
}): MenuItemConstructorOptions[] {
  if (!summary.count) return [];
  const head = `${summary.count === 1 ? "One thing needs" : `${summary.count} things need`} you${summary.now ? ` · ${summary.now} now` : ""}`;
  return [
    { label: head, enabled: false },
    ...summary.items.slice(0, MENU_ITEMS).map((item): MenuItemConstructorOptions => ({
      label: menuTitle(item.title),
      submenu: [
        {
          label:
            "card" in item.open || item.open.target.execution_id
              ? "Open in Needs you"
              : "Open the chat",
          click: () =>
            "card" in item.open
              ? ports.openCard(item.open.card)
              : ports.openTarget(item.open.target),
        },
        ...(item.yesWord && item.cardId
          ? [
              { type: "separator" as const },
              { label: item.yesWord, click: () => decide(item, "approve") },
              { label: "Not now", click: () => decide(item, "not_now") },
            ]
          : []),
      ],
    })),
    ...(summary.count > MENU_ITEMS
      ? [
          {
            label: `${summary.count - MENU_ITEMS} more in Needs you`,
            click: () => ports.openNeedsYou(),
          },
        ]
      : []),
    { type: "separator" },
  ];
}
