// The stop line (Fable, STOP-LINE.txt; DESIGN-ROUND-START-TILES 10.6 line 3; A-KEYS-8 ruling 2): a
// start that is not lit does nothing from a key. Return, Space and p on a key that holds focus but
// is not lit (focus put there by code or by the pointer, the window not keyboard-led, no pointer
// over it) start nothing, open no connect page and pin nothing; focus stays. A lit key acts as
// before, and a pointer press acts as before.
import type { ReactNode } from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import type { ListedStarter } from "../../src/renderer/app/work/areas";
import { StarterTile } from "../../src/renderer/app/work/StarterTile";
import { useRovingList } from "../../src/renderer/components/use-roving-list";
import { ringsFollowTab } from "../../src/renderer/lib/keyboard-focus";
import { openMainWindow, railTo } from "./open-main-window";
import { connector, engineWith } from "./work-fixtures";

const starter = (extra: Partial<ListedStarter> = {}): ListedStarter => ({
  id: "prospecting",
  skill: "prospecting",
  kind: "people",
  title: "People to sell to",
  say: "Find me ",
  whole: false,
  acts: false,
  canRun: true,
  needsName: null,
  ...extra,
});

/** The page's roving list around the keys, as on an area page: it eats a held key's repeats (S1). */
function Grid({ children }: { children: ReactNode }) {
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ columns: true });
  return (
    <div ref={ref} onKeyDown={onKeyDown} onFocus={onFocus}>
      {children}
    </div>
  );
}

/** A key in a list, with a button before it so a Tab or an arrow can make the window keyboard-led. */
function tile(one: ListedStarter = starter()) {
  const calls = { onStart: vi.fn(), onConnect: vi.fn(), onPin: vi.fn() };
  render(
    <Grid>
      <ul>
        <li>
          <button type="button">Before</button>
        </li>
        <StarterTile
          starter={one}
          mark="people"
          pinned={false}
          isNew={false}
          app={one.canRun ? null : { ...connector("hubspot", "HubSpot", "crm"), monogram: "HS" }}
          made={null}
          waits={false}
          {...calls}
        />
      </ul>
    </Grid>,
  );
  return { key: screen.getByRole("button", { name: one.title }), ...calls };
}

const counts = (calls: ReturnType<typeof tile>) => [
  calls.onStart.mock.calls.length,
  calls.onConnect.mock.calls.length,
  calls.onPin.mock.calls.length,
];

let stop: () => void;
beforeEach(() => {
  stop = ringsFollowTab();
});
afterEach(() => stop());

describe("a start that is not lit does nothing from a key (STOP-LINE)", () => {
  it("1. focus by code, not keyboard-led, no pointer: Return, Space and p call nothing; focus stays", async () => {
    const user = userEvent.setup();
    const one = tile();
    act(() => one.key.focus());
    expect(one.key).not.toHaveClass("raise");
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    await user.keyboard("p");
    expect(counts(one)).toEqual([0, 0, 0]);
    expect(one.key).not.toHaveClass("raise");
    expect(document.activeElement).toBe(one.key);
  });

  it("1b. the same with a whole start: Return, Space and p call nothing; focus stays", async () => {
    const user = userEvent.setup();
    const one = tile(
      starter({ title: "Who to answer first", say: "Who should I answer first?", whole: true }),
    );
    act(() => one.key.focus());
    expect(one.key).not.toHaveClass("raise");
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    await user.keyboard("p");
    expect(counts(one)).toEqual([0, 0, 0]);
    expect(one.key).not.toHaveClass("raise");
    expect(document.activeElement).toBe(one.key);
  });

  it("2. the same with a start that needs an app (the connect path): 0 calls", async () => {
    const user = userEvent.setup();
    const one = tile(starter({ canRun: false, needs: "sales", needsName: "a CRM" }));
    act(() => one.key.focus());
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    await user.keyboard("p");
    expect(counts(one)).toEqual([0, 0, 0]);
    expect(document.activeElement).toBe(one.key);
  });

  it("3. the pointer enters that key, then Return: it begins, once", async () => {
    const user = userEvent.setup();
    const one = tile();
    act(() => one.key.focus());
    fireEvent.pointerEnter(one.key.closest("li") as HTMLElement);
    expect(one.key).toHaveClass("raise");
    await user.keyboard("{Enter}");
    expect(counts(one)).toEqual([1, 0, 0]);
  });

  it("4. keyboard-led with focus on the key: lit, Return begins it once, p pins", async () => {
    const user = userEvent.setup();
    const one = tile();
    screen.getByRole("button", { name: "Before" }).focus();
    await user.keyboard("{Tab}");
    expect(document.activeElement).toBe(one.key);
    expect(one.key).toHaveClass("raise");
    await user.keyboard("{Enter}");
    expect(one.onStart).toHaveBeenCalledTimes(1);
    await user.keyboard("p");
    expect(one.onPin).toHaveBeenCalledTimes(1);
  });

  it("5. a pointer press on a key that is not lit begins it, once", async () => {
    const user = userEvent.setup();
    const one = tile();
    await user.click(one.key);
    expect(counts(one)).toEqual([1, 0, 0]);
  });

  it("6. a held Return on a lit key begins it once", async () => {
    const user = userEvent.setup();
    const one = tile();
    screen.getByRole("button", { name: "Before" }).focus();
    await user.keyboard("{Tab}");
    expect(one.key).toHaveClass("raise");
    await user.keyboard("{Enter>5}");
    expect(one.onStart).toHaveBeenCalledTimes(1);
  });
});

/** main's menu, as the window hears it: `send` plays an item chosen (Command-[ is "back"). */
function fakeMenu() {
  let listener: (cmd: MenuCommand) => void = () => undefined;
  return {
    send: (cmd: MenuCommand) => act(() => listener(cmd)),
    menu: {
      onCommand: (l: (cmd: MenuCommand) => void) => {
        listener = l;
        return () => {
          listener = () => undefined;
        };
      },
      setUndo: () => undefined,
      setNav: () => undefined,
      setGo: () => undefined,
    },
  };
}

// A come-back made by a key lights the row he left, and Return acts on it (DESIGN-ROUND-START-TILES
// 10.8; A-KEYS-12 item 3): his own press on a thing shown lit, as a pointer press there would be. A
// run sends, buys and posts nothing without his yes. The stop line's own proof, a start focused by
// code in a window not keyboard-led, is tests 1 and 1b above, for both kinds of start.
describe("the come-back path, made by a key", () => {
  it("having left a start that filled the box, gone by the rail and come back by Command-[, the start is lit and Return fills the box", async () => {
    const engine = engineWith();
    const { send, menu } = fakeMenu();
    const { user } = await openMainWindow({ engine, bridge: { menu } });
    await railTo(user, "Sales");
    const sales = await screen.findByRole("region", { name: "Sales" });
    await user.click(await within(sales).findByRole("button", { name: "People to sell to" }));
    const field = () =>
      screen.getByRole("main").querySelector<HTMLTextAreaElement>("[data-area-box]");
    // The press filled the box: the start waits there for the rest of its sentence.
    await waitFor(() => expect(field()).toHaveAttribute("placeholder", "Find me …"));
    // He empties it again (Escape in the box), so what fills it after the come-back is the Return.
    act(() => field()?.focus());
    await user.keyboard("{Escape}");
    await waitFor(() => expect(field()).not.toHaveAttribute("placeholder", "Find me …"));
    await railTo(user, "Calendar");
    await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
    send("back");
    await screen.findByRole("region", { name: "Sales" });
    const again = await screen.findByRole("button", { name: "People to sell to" });
    await waitFor(() => expect(document.activeElement).toBe(again));
    expect(document.documentElement.dataset.keyboard).toBe("");
    await waitFor(() => expect(again).toHaveClass("raise"));
    expect(field()).not.toHaveAttribute("placeholder", "Find me …");
    await user.keyboard("{Enter}");
    await waitFor(() => expect(field()).toHaveAttribute("placeholder", "Find me …"));
    expect(engine.requests.filter((r) => r.method === "prompt.submit")).toEqual([]);
  });
  it("having begun a whole start that opened its chat, gone by the rail and come back by Command-[ twice, the start is lit and Return begins a second run", async () => {
    const engine = engineWith();
    const { send, menu } = fakeMenu();
    const { user } = await openMainWindow({ engine, bridge: { menu } });
    await railTo(user, "Sales");
    const sales = await screen.findByRole("region", { name: "Sales" });
    await user.click(await within(sales).findByRole("button", { name: "Who to answer first" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
    // What the press began: the run's own requests, counted once it has opened its chat.
    const runs = () => engine.calls.filter((call) => call === "prompt.submit").length;
    await waitFor(() => expect(runs()).toBe(1));
    await railTo(user, "Calendar");
    send("back");
    send("back");
    await screen.findByRole("region", { name: "Sales" });
    const again = await screen.findByRole("button", { name: "Who to answer first" });
    await waitFor(() => expect(document.activeElement).toBe(again));
    expect(document.documentElement.dataset.keyboard).toBe("");
    await waitFor(() => expect(again).toHaveClass("raise"));
    await user.keyboard("{Enter}");
    await waitFor(() => expect(runs()).toBe(2));
  });
});
