// Opens the whole main window as the user sees it, over a fake engine and a fake window.atlas.
import type { FakeKeys } from "./fake-keys";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type {
  AtlasBridge,
  SocketConnectionState,
  HeardOutcome,
  OwnSignIn,
  ServerConnection,
  SignInVerdict,
} from "../../src/preload/bridge";
import { DEV_SERVER, FakeCompose, FakeWindowShown, fakeBridge } from "./fake-bridge";
import { AtlasReach } from "../../src/shared/reach";
import { EMPTY } from "../../preview/samples/empty";
import { SAMPLES } from "../../preview/samples/sample";
import { backsApi } from "../../src/renderer/api/backs";
import { chatApi } from "../../src/renderer/api/chat-engine";
import { accountApi, engineRep } from "../../src/renderer/api/engine-account";
import { documentsApi } from "../../src/renderer/api/engine-documents";
import { routinesApi } from "../../src/renderer/api/engine-routines";
import { meetingsApi, recordingActionsApi } from "../../src/renderer/api/live-meetings";
import { remindersApi } from "../../src/renderer/api/person";
import { filesApi } from "../../src/renderer/api/published-files";
import type { EngineClient } from "../../src/shared/engine-client";
import { applyTestSources, type TestSourcePatch } from "./test-sources";

export type TestBuild = "packaged" | "dev" | "tests";
export type TestServed = {
  meetings?: "engine" | "sample" | "empty";
  routines?: "engine" | "sample" | "empty";
  documents?: "engine" | "sample" | "empty";
  reminders?: "sample" | "empty";
  account?: "engine" | "sample";
  files?: "engine" | "sample";
};
import type { CopyShelf } from "../../src/renderer/api/page-copy";
import { MainWindow } from "../../src/renderer/app/MainWindow";
import { WORK } from "../../src/renderer/app/shell/nav";
import { setPressUndoMs, UNDO_MS } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";

export { DEV_SERVER };

export interface MainWindowOptions {
  /** Which build's defaults the window reads; "tests" when not given. */
  build?: TestBuild;
  /** Other servers for some groups than the test defaults: `{ meetings: "engine" }`. */
  served?: TestServed;
  /** A fresh one when not given. */
  engine?: FakeEngine;
  /** What main knows of the user's server; null when Atlas isn't set up. */
  server?: ServerConnection | null;
  /**
   * Over what the build's map serves; a test that gives `routines` or `documents` serves that whole
   * group.
   */
  sources?: TestSourcePatch;
  platform?: string;
  fullScreen?: boolean;
  /** Onboarded, everything allowed, when not given. */
  computer?: FakeComputer;
  bridge?: Partial<AtlasBridge>;
  /** The defaults when not given. */
  keys?: FakeKeys;
  /** None when not given. */
  pageCopy?: CopyShelf;
}

/**
 * Main's answer on whether the server takes this computer's sign-in, and how many times the window
 * asked.
 */
export const signIn: { verdict: SignInVerdict; asked: number } = {
  verdict: "signed-in",
  asked: 0,
};

/** Why Atlas on this computer stopped as it started, and when it said so; a test sets it. */
export const engineStart: { cantStart: { said: string; at: number } | null } = {
  cantStart: null,
};

/** Main's one connection state (`shared/reach.ts`), a fresh one for each window opened. */
export const main = { atlasReach: new AtlasReach() };

/** A fresh one for each window opened. */
export const mainWindow = { shown: new FakeWindowShown() };

/** A spoken yes's Undo runs out, on a fake clock: what it held goes. */
export const undoRunsOut = () => act(() => vi.advanceTimersByTimeAsync(UNDO_MS + 1));

/** The main window was shown (true), or hidden or minimised (false). */
export function windowShown(shown: boolean): void {
  act(() => mainWindow.shown.show(shown));
}

export function composeSocket(state: SocketConnectionState): void {
  act(() => main.atlasReach.socket("compose", state));
}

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
    cantStart: () => engineStart.cantStart,
    shown: mainWindow.shown,
    ...(options.platform !== undefined ? { platform: options.platform } : {}),
    ...(options.keys !== undefined ? { keys: options.keys } : {}),
    ...(options.fullScreen !== undefined ? { fullScreen: options.fullScreen } : {}),
    openSignIn,
    compose,
  });
  // A pressed yes acts at once in the tests (its undo is tested on its own); spoken ones keep theirs.
  setPressUndoMs(0);
  window.atlas = { ...bridge, ...options.bridge };
  const { container } = render(
    <MainWindow
      pageCopy={options.pageCopy ?? null}
      configure={(client) =>
        configureTestSources(client, options.build ?? "tests", served(options), options.sources)
      }
    />,
  );
  await drawn(container);
  /**
   * The user says these words with the Compose key over the window: what the window answers they
   * did.
   */
  const say = async (words: string, dropped?: () => boolean): Promise<HeardOutcome> => {
    let outcome: HeardOutcome = { kind: "unhandled" };
    await act(async () => {
      outcome = await compose.say(words, {
        ...(dropped !== undefined ? { dropped } : {}),
      });
    });
    return outcome;
  };
  /**
   * `openSignIn`: the sign-in pages the window asked main to open in the user's browser; `compose`:
   * what the window last said of its screen.
   */
  return { user: userEvent.setup(), engine, computer, openSignIn, compose, say };
}

/**
 * A user whose every click and key moves a fake clock on, rather than waiting for its next real
 * 20 ms step (`shouldAdvanceTime`, several times that on a busy runner). Only for a file that
 * leaves going back to real timers to dom-setup's clean-up: switched back in the file's own
 * afterEach, before the clean-up's one fake frame, jsdom's frame timer stays on the fake clock and
 * the real-timer tests after it in the window get no animation frame.
 */
export const userOnTheClock = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

function served({ sources = {}, served }: MainWindowOptions): TestServed {
  return {
    ...(sources.routines ? { routines: "empty" } : {}),
    ...(sources.documents ? { documents: "empty" } : {}),
    ...served,
  };
}

function configureTestSources(
  engine: EngineClient,
  build: TestBuild,
  overrides: TestServed,
  sources?: TestSourcePatch,
): void {
  const proactivity = build !== "packaged";
  const meetings = overrides.meetings ?? (build === "tests" ? "empty" : "engine");
  const routines = overrides.routines ?? "engine";
  const documents = overrides.documents ?? "engine";
  const reminders = overrides.reminders ?? (build === "dev" ? "sample" : "empty");
  const account = overrides.account ?? (build === "dev" ? "sample" : "engine");
  const files = overrides.files ?? (build === "dev" ? "sample" : "engine");
  const briefs = documents === "engine";
  backsApi.replace(engine, { proactivity, ...(briefs ? { briefs: true } : {}) });
  if (meetings === "empty") {
    meetingsApi.replace(engine, EMPTY.meetings);
    recordingActionsApi.replace(engine, {});
    chatApi.override(engine, { ...EMPTY.pageAsks, pageAsks: undefined });
  } else if (meetings === "sample") {
    meetingsApi.replace(engine, SAMPLES.meetings);
    recordingActionsApi.replace(engine, {});
    chatApi.override(engine, { ...SAMPLES.pageAsks, pageAsks: undefined });
  }
  if (routines === "empty") routinesApi.replace(engine, EMPTY.routines);
  else if (routines === "sample") routinesApi.replace(engine, SAMPLES.routines);
  if (documents === "empty") documentsApi.replace(engine, EMPTY.documents);
  else if (documents === "sample") documentsApi.replace(engine, SAMPLES.documents);
  remindersApi.replace(engine, reminders === "sample" ? SAMPLES.reminders : EMPTY.reminders);
  if (account === "sample")
    accountApi.replace(engine, { ...engineRep(engine), ...SAMPLES.account });
  if (files === "sample") filesApi.replace(engine, SAMPLES.files);
  if (sources) applyTestSources(engine, sources);
}

function allowed(): FakeComputer {
  const computer = new FakeComputer();
  computer.allowAll();
  return computer;
}

/** The window draws nothing until its page copy is read (`usePageCopy`): waits for its first
 * draw. Settling draws it on any clock; a copy given up on after its real-time wait outlasts the
 * settles, and waitFor sees it, as long as `setTimeout` isn't faked. */
async function drawn(container: HTMLElement): Promise<void> {
  for (let settles = 0; settles < DRAW_SETTLES; settles += 1) {
    await settle();
    if (container.hasChildNodes()) return;
  }
  await waitFor(() => {
    if (!container.hasChildNodes()) throw new Error("The window hasn't drawn yet");
  });
  await settle();
}

const DRAW_SETTLES = 20;

/** Let promises and the frames they set off land. */
export async function settle(): Promise<void> {
  await act(async () => {
    if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(0);
    else await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

/** Goes to one of the rail's pages, as the user would: its row, the Work flyout menu for Work and
 * its areas, or the account row's menu for What Atlas did, Connectors and Settings. */
export async function railTo(user: ReturnType<typeof userEvent.setup>, page: string | RegExp) {
  const rail = within(await screen.findByRole("navigation", { name: "Atlas" }));
  const named = ({ label }: { label: string }) =>
    typeof page === "string" ? page === label : page.test(label);
  const isWorkPage = typeof page === "string" ? page === "Work" : page.test("Work");
  if (isWorkPage || WORK.some(named)) {
    await user.click(rail.getByRole("button", { name: /^Work/ }));
    const open = await screen.findByRole("menu", { name: "Work" });
    const item = isWorkPage
      ? /^All work$/
      : typeof page === "string"
        ? new RegExp(`^${page}(,|$)`)
        : page;
    return user.click(within(open).getByRole("menuitem", { name: item }));
  }
  const target =
    page === "Rolodex"
      ? "People"
      : page instanceof RegExp && page.test("Rolodex")
        ? "People"
        : page;
  const row = rail.queryByRole("button", { name: target });
  if (row) return user.click(row);
  const offRail =
    target === "Calendar" ||
    target === "Routines" ||
    target === "Connectors" ||
    (target instanceof RegExp &&
      (target.test("Calendar") || target.test("Routines") || target.test("Connectors")));
  if (offRail) {
    const query =
      typeof target === "string"
        ? target
        : target.test("Calendar")
          ? "Calendar"
          : target.test("Routines")
            ? "Routines"
            : "Connectors";
    await user.click(rail.getByRole("button", { name: /^Search or ask/ }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByRole("combobox"), query);
    const options = await within(dialog).findAllByRole("option", {
      name: new RegExp(`^${query}(\\s*↵)?$`),
    });
    const option = options.find((el) => el.getAttribute("data-group") === "Go to") ?? options[0];
    if (!option) throw new Error(`no palette option for ${query}`);
    return user.click(option);
  }
  await user.click(rail.getByRole("button", { name: /account and settings/ }));
  const open = await screen.findByRole("menu", { name: "Account and settings" });
  await user.click(within(open).getByRole("menuitem", { name: target }));
}

export async function openAccountMenu(user: ReturnType<typeof userEvent.setup>) {
  const rail = await screen.findByRole("navigation", { name: "Atlas" });
  await user.click(within(rail).getByRole("button", { name: /account and settings/ }));
  return screen.findByRole("menu", { name: "Account and settings" });
}

/**
 * Settings open at one section, reached as the user does: the account row's menu, then the section.
 */
export async function settingsTo(user: ReturnType<typeof userEvent.setup>, section: string) {
  await railTo(user, "Settings");
  await user.click(
    within(await screen.findByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: section,
    }),
  );
  return screen.findByRole("region", { name: section, hidden: true });
}

/**
 * The card named `name` on Needs you or Home, open: a card that is only a line is opened from it
 * first.
 */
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

/** A card's region by its printed title, or by the engine's summary its description says. */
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

/** A row's name by its printed title: the title, then its state ("…, needs your yes"). */
export const rowOf = (title: string) =>
  new RegExp(`^${title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}, `);

/** `, new` follows the printed title while the user hasn't seen it. */
export const actOf = (title: string) =>
  new RegExp(`^${title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(, new)?$`);

/**
 * Found by the card's printed title, an older "<kind>: <title>" name, or the summary its
 * description says.
 */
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

/** What a row that opens in place shows under it; null while it is shut. */
export function openedUnder(row: HTMLElement): HTMLElement | null {
  return row.closest("li")?.querySelector<HTMLElement>("[data-open-row]") ?? null;
}

/**
 * On Home a result is a line until opened, so the line is clicked first and its body under it
 * returned.
 */
export async function shownCard(name: string | RegExp): Promise<HTMLElement> {
  const found = await waitFor(() => {
    const open = screen.queryByRole("region", { name: cardOf(name) });
    if (open) return { open };
    return { line: lineFor(name) };
  });
  if (found.open) return found.open;
  const line = found.line;
  const shown = line ? openedUnder(line) : null;
  if (shown) return shown;
  act(() => line?.click());
  return waitFor(() => {
    const body = line ? openedUnder(line) : null;
    return body ?? screen.getByRole("region", { name: cardOf(name) });
  });
}

/** Goes to a page that isn't in the rail as the user does: ⌘K, its name, Enter. */
export async function searchTo(user: ReturnType<typeof userEvent.setup>, page: string) {
  await user.click(screen.getByRole("button", { name: "Search or ask" }));
  const dialog = await screen.findByRole("dialog", { name: "Search" });
  await user.type(within(dialog).getByRole("combobox", { name: "Search" }), page);
  await user.click(await within(dialog).findByRole("option", { name: new RegExp(`^${page}`) }));
}

/** The window's own region repeating the capsule's outcome for a screen reader is left out. */
export const statuses = () =>
  screen
    .queryAllByRole("status")
    .filter((status) => !status.hasAttribute("data-heard-status"))
    .map((status) => status.textContent);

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

export async function openOffer(user: ReturnType<typeof userEvent.setup>, name: string) {
  await user.click(await screen.findByRole("button", { name }));
  return screen.findByRole("region", { name });
}

export async function pickKind(user: ReturnType<typeof userEvent.setup>, kind: string | RegExp) {
  const keys = await screen.findByRole("tablist", { name: "Sections" });
  await user.click(within(keys).getByRole("tab", { name: kind }));
}

export const shownKind = async () =>
  within(await screen.findByRole("tablist", { name: "Sections" })).getByRole("tab", {
    selected: true,
  }).textContent ?? "";
