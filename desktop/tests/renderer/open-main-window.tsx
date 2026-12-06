// Opens the whole main window as the rep sees it: a fake engine behind the socket (chat, and what
// else the engine serves, the Rolodex among it), a fake window.atlas, and the data each
// test supplies behind the renderer's API layer.
import type { FakeKeys } from "./fake-keys";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type {
  AtlasBridge,
  ConnectionState,
  HeardOutcome,
  OwnSignIn,
  ServerConnection,
  SignInVerdict,
} from "../../src/preload/bridge";
import { DEV_SERVER, FakeCompose, FakeWindowShown, fakeBridge } from "./fake-bridge";
import { AtlasReach } from "../../src/shared/reach";
import type { AtlasSources } from "../../src/renderer/api/sources";
import { type Build, type Served, sourcesFor } from "../../src/renderer/api/source-map";
import type { CopyShelf } from "../../src/renderer/api/page-copy";
import { MainWindow } from "../../src/renderer/app/MainWindow";
import { WORK } from "../../src/renderer/app/shell/nav";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";

export { DEV_SERVER };

export interface MainWindowOptions {
  /** Which build's map the window reads (`api/source-map.ts`); the tests' when not given. */
  build?: Build;
  /** Other servers for some groups than the build's: `{ meetings: "engine" }`. */
  served?: Served;
  /** The engine behind the chat socket; a fresh one when not given. */
  engine?: FakeEngine;
  /** What main knows of the rep's server; null when Atlas isn't set up. */
  server?: ServerConnection | null;
  /** The data behind each page, over what the build's map serves: the fake engine where the
   * engine serves it, else empty. A test that gives `routines` or `documents` serves that whole
   * group, the rest of it empty. */
  sources?: Partial<AtlasSources>;
  platform?: string;
  /** Whether the main window starts in full screen. */
  fullScreen?: boolean;
  /** This computer's permissions and onboarding; onboarded, everything allowed, when not given. */
  computer?: FakeComputer;
  /** Parts of window.atlas a test replaces. */
  bridge?: Partial<AtlasBridge>;
  /** The keys main keeps; the defaults when not given. */
  keys?: FakeKeys;
  /** Where the window keeps its page copy; none when not given. */
  pageCopy?: CopyShelf;
}

/** What main says when asked whether the server takes this computer's sign-in, which a test
 * changes, and how many times the window has asked. */
export const signIn: { verdict: SignInVerdict; asked: number } = {
  verdict: "signed-in",
  asked: 0,
};

/** Main's one connection state, as main keeps it (`shared/reach.ts`): fed what the window reports
 * of its chat socket, each check it asks, and main's own socket (Compose's), which a test moves
 * with `composeSocket`. A fresh one for each window opened. */
export const main = { atlasReach: new AtlasReach() };

/** The main window as main sees it: shown, or hidden or minimised. A fresh one for each window
 * opened. */
export const mainWindow = { shown: new FakeWindowShown() };

/** The main window was shown (true), or hidden or minimised (false). */
export function windowShown(shown: boolean): void {
  act(() => mainWindow.shown.show(shown));
}

/** Main's own socket (Compose's) moved. */
export function composeSocket(state: ConnectionState): void {
  act(() => main.atlasReach.socket("compose", state));
}

/** Opens the main window and lets it connect. */
export async function openMainWindow(options: MainWindowOptions = {}) {
  const engine = options.engine ?? new FakeEngine();
  vi.stubGlobal("WebSocket", engine.WebSocket);
  const server = options.server === undefined ? DEV_SERVER : options.server;
  const computer = options.computer ?? allowed();
  const openSignIn = vi.fn<(url: string, own?: OwnSignIn) => Promise<void>>(async () => undefined);
  const compose = new FakeCompose();
  main.atlasReach = new AtlasReach();
  mainWindow.shown = new FakeWindowShown();
  signIn.asked = 0;
  const bridge = fakeBridge({
    computer,
    server,
    checked: () => {
      signIn.asked += 1;
      return signIn.verdict;
    },
    main: main.atlasReach,
    shown: mainWindow.shown,
    platform: options.platform,
    keys: options.keys,
    fullScreen: options.fullScreen,
    openSignIn,
    compose,
  });
  // A pressed yes acts at once in the tests (its undo is tested on its own); spoken ones keep theirs.
  setPressUndoMs(0);
  window.atlas = { ...bridge, ...options.bridge };
  render(
    <MainWindow
      pageCopy={options.pageCopy ?? null}
      sources={(client) => ({
        ...sourcesFor({ engine: client, build: options.build ?? "tests", served: served(options) }),
        ...options.sources,
      })}
    />,
  );
  await settle();
  /** The rep says these words with the Compose key over the window, as main hands them over: what
   * the window answers they did. */
  const say = async (
    words: string,
    dropped?: () => boolean,
    confirm = true,
  ): Promise<HeardOutcome> => {
    let outcome: HeardOutcome = { kind: "unhandled" };
    await act(async () => {
      outcome = await compose.say(words, { dropped, confirm });
    });
    return outcome;
  };
  /** `openSignIn`: the sign-in pages the window asked main to open in the rep's browser;
   * `compose`: what the window last said of its screen to main. */
  return { user: userEvent.setup(), engine, computer, openSignIn, compose, say };
}

/** The servers a test chooses: a fake that gives a group's read (FakeRoutines, FakeDocuments)
 * stands for the whole group, never beside the fake engine's. */
function served({ sources = {}, served }: MainWindowOptions): Served {
  return {
    ...(sources.routines ? { routines: "empty" } : {}),
    ...(sources.documents ? { documents: "empty" } : {}),
    ...served,
  };
}

function allowed(): FakeComputer {
  const computer = new FakeComputer();
  computer.allowAll();
  return computer;
}

/** Let promises and the frames they set off land. */
export async function settle(): Promise<void> {
  await act(async () => {
    if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(0);
    else await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

/** Goes to one of the rail's pages, as the user would: its row, an area's row under Work, or the
 * account row's menu for What Atlas did, Connectors and Settings (ESO-415). */
export async function railTo(user: ReturnType<typeof userEvent.setup>, page: string | RegExp) {
  const rail = within(await screen.findByRole("navigation", { name: "Atlas" }));
  const row = rail.queryByRole("button", { name: page });
  if (row) return user.click(row);
  const named = ({ label }: { label: string }) =>
    typeof page === "string" ? page === label : page.test(label);
  if (WORK.some(named)) {
    // An area's row says after its name what needs the user there; hidden, its chevron shows it.
    const area = typeof page === "string" ? new RegExp(`^${page}(,|$)`) : page;
    if (!rail.queryByRole("button", { name: area }))
      await user.click(rail.getByRole("button", { name: "Show or hide the areas" }));
    return user.click(rail.getByRole("button", { name: area }));
  }
  await user.click(rail.getByRole("button", { name: /account and settings/ }));
  const open = await screen.findByRole("menu", { name: "Account and settings" });
  await user.click(within(open).getByRole("menuitem", { name: page }));
}

/** The rail's account menu, opened from the account row (ESO-415): the account line, What Atlas
 * did, Connectors with its count, and Settings. */
export async function openAccountMenu(user: ReturnType<typeof userEvent.setup>) {
  const rail = await screen.findByRole("navigation", { name: "Atlas" });
  await user.click(within(rail).getByRole("button", { name: /account and settings/ }));
  return screen.findByRole("menu", { name: "Account and settings" });
}

/** Settings open at one section ("Auto-review", "Voice and keys"…), which shows alone, the way the
 * user gets there: Settings in the account row's menu, then the section in Settings' own list. */
export async function settingsTo(user: ReturnType<typeof userEvent.setup>, section: string) {
  await railTo(user, "Settings");
  await user.click(
    within(await screen.findByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: section,
    }),
  );
  // Hidden too: a section can open a dialog over itself (Billing's card box).
  return screen.findByRole("region", { name: section, hidden: true });
}

/** The card named `name` on Needs you or Home, open: one thing is open at a time there and the
 * rest are a line each (ESO-101), so a card that is only a line is opened from it first. */
export async function openCard(
  user: ReturnType<typeof userEvent.setup>,
  name: string | RegExp,
): Promise<HTMLElement> {
  const open = screen.queryByRole("region", { name: cardOf(name) });
  if (open) return open;
  const line = await waitFor(() => lineFor(name));
  await user.click(line);
  return screen.findByRole("region", { name: cardOf(name) });
}

/** A card's region by the name a test knows it by: its printed title, which names it (R120, D-b2),
 * or the engine's summary, which its description says. */
export const cardOf =
  (name: string | RegExp) =>
  (accessible: string, element: Element): boolean => {
    const said = (text: string) =>
      typeof name === "string" ? text.trim() === name : name.test(text.trim());
    return (
      said(accessible) ||
      (element.getAttribute("aria-describedby") ?? "")
        .split(" ")
        .some((id) => said(document.getElementById(id)?.textContent ?? ""))
    );
  };

/** A row's name by its printed title: the title, then its state (R120, "…, needs your yes"). */
export const rowOf = (title: string) =>
  new RegExp(`^${title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}, `);

/** A row for something Atlas did or found, by its printed title: `, new` follows while the user
 * hasn't seen it (R143, R136 extended), nothing once seen. */
export const actOf = (title: string) =>
  new RegExp(`^${title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(, new)?$`);

/** The line standing for the card `name` names: named by its printed title and then its state
 * ("Invite Elena Ruiz to Contoso expansion, needs your yes", R120), so found by that title, by an
 * older "<kind>: <title>" name, or by the card's own summary, which its description says. */
export function lineFor(name: string | RegExp): HTMLElement {
  const words = typeof name === "string" ? name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") : null;
  const said: RegExp = words !== null ? new RegExp(`(^|: )${words}(,|$)`) : (name as RegExp);
  const lines = screen
    .getAllByRole("button")
    .filter((button) => !button.closest('nav[aria-label="Atlas"]'));
  const named = lines.find((button) => said.test(accessibleNameOf(button)));
  const described =
    named ??
    (typeof name === "string"
      ? lines.find((button) => descriptionOf(button).includes(name))
      : lines.find((button) => name.test(descriptionOf(button))));
  if (!described) throw new Error(`No line named ${String(name)}`);
  return described;
}

const accessibleNameOf = (button: HTMLElement) =>
  (button.getAttribute("aria-label") ?? button.textContent ?? "").trim();

const descriptionOf = (button: HTMLElement) =>
  (button.getAttribute("aria-describedby") ?? "")
    .split(" ")
    .map((id) => document.getElementById(id)?.textContent ?? "")
    .join(" ");

/** What a row that opens in place shows under it (Home's Today's output: the row grows, with no
 * second card, inside the row's own raised surface, R46); null while it is shut. */
export function openedUnder(row: HTMLElement): HTMLElement | null {
  return row.closest("li")?.querySelector<HTMLElement>("[data-open-row]") ?? null;
}

/** The card named `name`, open, found as `findByRole` finds a region; on Home a result is a line
 * in Today's output until it is opened, so that line is clicked first, and what it shows is the
 * row's body under it, not a card of its own. */
export async function shownCard(name: string | RegExp): Promise<HTMLElement> {
  const found = await waitFor(() => {
    const open = screen.queryByRole("region", { name: cardOf(name) });
    if (open) return { open };
    // A line on the page, never the rail's page of the same name.
    return { line: lineFor(name) };
  });
  if (found.open) return found.open;
  const line = found.line;
  // A row already open shows its body under it; a click would shut it.
  const shown = line ? openedUnder(line) : null;
  if (shown) return shown;
  act(() => line?.click());
  return waitFor(() => {
    const body = line ? openedUnder(line) : null;
    return body ?? screen.getByRole("region", { name: cardOf(name) });
  });
}

/** Goes to a page that isn't in the rail (What Atlas knows, What Atlas did, From your files,
 * Documents) the way the rep does since the five-page rail: ⌘K, its name, Enter. */
export async function searchTo(user: ReturnType<typeof userEvent.setup>, page: string) {
  // Waits for the key: a window given a page copy draws once that copy is read, which can land
  // after openMainWindow settles (docs/flaky-tests.md).
  await user.click(await screen.findByRole("button", { name: "Search or ask" }));
  const dialog = await screen.findByRole("dialog", { name: "Search" });
  await user.type(within(dialog).getByRole("combobox", { name: "Search" }), page);
  await user.click(await within(dialog).findByRole("option", { name: new RegExp(`^${page}`) }));
}

/** What every status on screen says (a toast, a banner, a note), read by role. */
/** The page's status lines; the window's own region repeating the capsule's outcome for a screen
 * reader (R28) is left out. */
export const statuses = () =>
  screen
    .queryAllByRole("status")
    .filter((status) => !status.hasAttribute("data-heard-status"))
    .map((status) => status.textContent);

/** Presses a choice a card keeps behind its More key (FIX-SPEC-R5 R4): opens More, then picks it. */
export async function pickMore(
  user: ReturnType<typeof userEvent.setup>,
  card: HTMLElement,
  name: string | RegExp,
) {
  await user.click(within(card).getByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("menuitem", { name }));
}

/** The choices behind a card's More key, read by opening it and closing it again. */
export async function moreItems(
  user: ReturnType<typeof userEvent.setup>,
  card: HTMLElement,
): Promise<string[]> {
  await user.click(within(card).getByRole("button", { name: "More" }));
  const items = (await screen.findAllByRole("menuitem")).map((item) => item.textContent ?? "");
  await user.keyboard("{Escape}");
  return items;
}

/** A suggestion Atlas offers on Routines, opened from its row into its card (REDESIGN-R5 09). */
export async function openOffer(user: ReturnType<typeof userEvent.setup>, name: string) {
  await user.click(await screen.findByRole("button", { name }));
  return screen.findByRole("region", { name });
}

/** The section Connectors' Add an app shows, picked from its section keys ("Sales 3", "All"). */
export async function pickKind(user: ReturnType<typeof userEvent.setup>, kind: string | RegExp) {
  const keys = await screen.findByRole("tablist", { name: "Sections" });
  await user.click(within(keys).getByRole("tab", { name: kind }));
}

/** The section Connectors' Add an app shows now, as its key says it ("Sales 3", "All"). */
export const shownKind = async () =>
  within(await screen.findByRole("tablist", { name: "Sections" })).getByRole("tab", {
    selected: true,
  }).textContent ?? "";
