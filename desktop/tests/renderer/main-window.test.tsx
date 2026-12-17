// The main window's shell: Home, the rail, Back and forward, and what holds it together.
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { homeGreetings } from "../../src/renderer/app/home/greeting";
import { SWIPE_GAP_MS } from "../../src/renderer/app/shell/swipe";
import { toast } from "../../src/renderer/components/toast";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, settle, statuses } from "./open-main-window";
import { FakeComputer } from "./fake-grants";
import type { MainWindowPage } from "../../src/preload/bridge";

const DANA = { name: "Dana Whitfield", addresses: [] };

describe("the main window", () => {
  it("opens a tray page requested before loading, and Back returns from Settings to Connectors", async () => {
    let destination: MainWindowPage | null = "connectors";
    let navigate: () => void = () => undefined;
    await openMainWindow({
      bridge: {
        mainWindow: {
          isFullScreen: async () => false,
          onFullScreen: () => () => undefined,
          isShown: async () => true,
          onShown: () => () => undefined,
          takeNavigation: async () => {
            const page = destination;
            destination = null;
            return page;
          },
          onNavigate: (listener) => {
            navigate = listener;
            return () => {
              navigate = () => undefined;
            };
          },
        },
      },
    });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Connectors" }),
    ).toBeInTheDocument();
    act(() => {
      destination = "settings";
      navigate();
    });
    await settle();
    expect(await screen.findByRole("heading", { level: 1, name: "Settings" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Account" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Back" })).not.toBeInTheDocument();
    const { default: userEvent } = await import("@testing-library/user-event");
    await userEvent.setup().keyboard("{Escape}");
    await settle();
    expect(screen.getByRole("heading", { level: 1, name: "Settings" })).toBeInTheDocument();
    await swipe(-1);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Connectors" }),
    ).toBeInTheDocument();
  });

  it("tray navigation cannot leave onboarding or a lost-permission takeover", async () => {
    for (const computer of [new FakeComputer({ onboarded: false }), new FakeComputer()]) {
      if (computer.onboarded) {
        computer.allowAll();
        computer.lost = ["mic"];
      }
      let navigate: () => void = () => undefined;
      let destination: MainWindowPage | null = "connectors";
      await openMainWindow({
        computer,
        bridge: {
          mainWindow: {
            isFullScreen: async () => false,
            onFullScreen: () => () => undefined,
            isShown: async () => true,
            onShown: () => () => undefined,
            takeNavigation: async () => {
              const page = destination;
              destination = null;
              return page;
            },
            onNavigate: (listener) => {
              navigate = listener;
              return () => {
                navigate = () => undefined;
              };
            },
          },
        },
      });
      act(() => {
        destination = "settings";
        navigate();
      });
      await settle();
      expect(screen.queryByRole("heading", { level: 1, name: "Settings" })).not.toBeInTheDocument();
      expect(
        screen.queryByRole("heading", { level: 1, name: "Connectors" }),
      ).not.toBeInTheDocument();
      expect(screen.queryByRole("navigation", { name: "Atlas" })).not.toBeInTheDocument();
      cleanup();
    }
  });

  it("opens on Home, greeting the user by first name with a line true of the moment", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 12, 9, 30));
    await openMainWindow({ sources: { rep: async () => DANA } });

    const heading = await screen.findByRole("heading", { level: 1, name: /\S/ });
    expect(homeGreetings(new Date(2026, 9, 12, 9, 30), DANA.name, true)).toContain(
      heading.textContent,
    );
    expect(screen.getByRole("button", { name: "Home" })).toHaveAttribute("aria-current", "page");
  });

  it("welcomes the user on their first Home, and greets them as back only after that", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 12, 9, 30));
    await openMainWindow({ sources: { rep: async () => DANA } });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Welcome to Atlas, Dana." }),
    ).toBeInTheDocument();
    cleanup();

    await openMainWindow({ sources: { rep: async () => DANA } });

    const again = await screen.findByRole("heading", { level: 1, name: /\S/ });
    expect(again.textContent).not.toBe("Welcome to Atlas, Dana.");
    expect(homeGreetings(new Date(2026, 9, 12, 9, 30), DANA.name)).toContain(again.textContent);
  });

  it("greets a user who has used Atlas before as back, even on this computer's first Home", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 12, 9, 30));
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Draft the renewal"]], "Acme");
    const listing = engine.handlers["session.list"];
    const held: (() => void)[] = [];
    engine.handlers["session.list"] = (params, reply) => {
      held.push(() => listing(params, reply));
    };
    await openMainWindow({ engine, sources: { rep: async () => DANA } });
    await screen.findByRole("textbox", { name: /ask/i });
    await settle();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("");

    act(() => held.splice(0).forEach((answer) => answer()));

    const heading = await screen.findByRole("heading", { level: 1, name: /\S/ });
    expect(heading.textContent).not.toBe("Welcome to Atlas, Dana.");
    expect(homeGreetings(new Date(2026, 9, 12, 9, 30), DANA.name)).toContain(heading.textContent);
    expect(localStorage.getItem("atlas.home.greeted")).not.toBeNull();
  });

  it("in a development build greets the rep by the name the engine knows, never the sample's", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 12, 9, 30));
    const engine = new FakeEngine();
    engine.rep.name = "Rowan Holland"; // allow-word: rep
    await openMainWindow({ engine, build: "dev" });

    const heading = await screen.findByRole("heading", { level: 1, name: /\S/ });
    expect(homeGreetings(new Date(2026, 9, 12, 9, 30), "Rowan", true)).toContain(
      heading.textContent,
    );
    vi.useRealTimers();
  });

  it("says one line of money on Home: only what was realized this month, never unrealized in-play money, and nothing at zero", async () => {
    await openMainWindow({
      sources: {
        rep: async () => DANA,
        financial: async () => ({
          month: "2026-10",
          in_play: [
            { book: "grow", currency: "USD", amount_cents: 3_120_000 },
            { book: "save", currency: "USD", amount_cents: 2_250_000 },
          ],
          realized: [],
        }),
      },
    });
    await screen.findByRole("heading", { level: 1, name: /\S/ });
    expect(screen.queryByRole("group", { name: /Grow|Save/ })).toBeNull();
    expect(screen.queryByText(/31,200/)).toBeNull();
    cleanup();
    await openMainWindow({
      sources: {
        financial: async () => ({
          month: "2026-10",
          in_play: [],
          realized: [
            { book: "grow", currency: "USD", amount_cents: 3_120_000 },
            { book: "save", currency: "USD", amount_cents: 2_250_000 },
          ],
        }),
      },
    });
    await screen.findByRole("heading", { level: 1, name: /\S/ });
    const realized = await screen.findByRole("group", {
      name: "Realized this month · Grow $31,200 · Save $22,500",
    });
    expect(realized).toBeVisible();
    expect(realized).toHaveTextContent("this month");
    expect(screen.queryByText(/^In play/)).toBeNull();
    cleanup();
    await openMainWindow({ sources: { rep: async () => DANA } });
    await screen.findByRole("heading", { level: 1, name: /\S/ });
    expect(screen.queryByText(/^(In play|Realized this month)/)).toBeNull();
    expect(screen.queryByRole("button", { name: "What makes it up" })).toBeNull();
  });

  it("greets a rep Atlas can't name yet without a name", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 12, 18, 5));
    await openMainWindow();

    const heading = await screen.findByRole("heading", { level: 1, name: /\S/ });
    expect(homeGreetings(new Date(2026, 9, 12, 18, 5), null, true)).toContain(heading.textContent);
  });

  it("greets the user anew when the clock minute turns while Home stays open", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    vi.setSystemTime(new Date(2026, 9, 12, 11, 59, 30));
    vi.spyOn(Math, "random").mockReturnValue(0);
    localStorage.setItem("atlas.home.greeted", "1");
    await openMainWindow({ sources: { rep: async () => DANA } });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Monday 11:59 AM · Ready, Dana" }),
    ).toBeInTheDocument();

    act(() => vi.advanceTimersByTime(60_000));

    expect(
      screen.getByRole("heading", { level: 1, name: "Monday 12:00 PM · Ready, Dana" }),
    ).toBeVisible();
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("Back returns to where the rep came from, and the top bar says where they are", async () => {
    const { user } = await openWithAcme();
    expect(screen.queryByRole("button", { name: "Back" })).not.toBeInTheDocument();

    await user.click(page("Acme"));
    expect(page("Acme")).toHaveAttribute("aria-current", "page");
    expect(within(breadcrumb()).getByText("Chats")).toBeVisible();
    expect(within(breadcrumb()).getByText("Acme")).toHaveAttribute("aria-current", "page");

    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(page("Home")).toHaveAttribute("aria-current", "page");
    expect(breadcrumb()).toHaveTextContent("");
    expect(screen.queryByRole("button", { name: "Back" })).not.toBeInTheDocument();
    expect(document.title).toBe("Home · Atlas");
  });

  it("Escape first only leaves the field the user is typing in, then never goes back (Rule B)", async () => {
    const { user } = await openWithAcme();
    await user.click(page("Acme"));
    await user.click(screen.getByRole("textbox", { name: "Message Atlas" }));

    await user.keyboard("{Escape}");
    expect(page("Acme")).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).not.toHaveFocus();

    await user.keyboard("{Escape}");
    expect(page("Acme")).toHaveAttribute("aria-current", "page");
  });

  it("two fingers swipe back and forward through where the rep has been", async () => {
    const { user } = await openWithAcme();
    await user.click(page("Acme"));

    await swipe(-1);
    expect(page("Home")).toHaveAttribute("aria-current", "page");
    await swipe(+1);
    expect(page("Acme")).toHaveAttribute("aria-current", "page");
  });

  it("the rail folds to icons and stays folded the next time Atlas opens", async () => {
    const { user } = await openMainWindow();
    await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(within(rail()).queryByText("Home")).not.toBeInTheDocument();
    expect(page("Home")).toBeInTheDocument();

    cleanup();
    await openMainWindow();
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    expect(within(rail()).queryByText("Home")).not.toBeInTheDocument();
  });

  it("on a narrow window the menu always shows its words, and is out of the way while closed", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    windowWidth(700);
    const { user } = await openMainWindow();
    expect(rail()).toHaveAttribute("inert");

    await user.click(screen.getByRole("button", { name: "Menu" }));
    expect(rail()).not.toHaveAttribute("inert");
    expect(within(rail()).getByText("Home")).toBeInTheDocument();
  });

  it("on a narrow window the menu closes once the user picks a page from it", async () => {
    windowWidth(700);
    const { user } = await openMainWindow();
    await user.click(screen.getByRole("button", { name: "Menu" }));
    expect(rail()).not.toHaveAttribute("inert");

    await user.click(page("Calendar"));
    expect(page("Calendar")).toHaveAttribute("aria-current", "page");
    expect(rail()).toHaveAttribute("inert");
  });

  it("the brand sits beside a Mac's traffic lights, as it does where there are none", async () => {
    // Beside the traffic lights the lockup, smaller, on the button home: the mark alone read as empty.
    await openMainWindow({ platform: "darwin" });
    expect(
      within(within(rail()).getByRole("button", { name: "Atlas home" })).getByRole("img", {
        name: "Atlas",
      }),
    ).toBeInTheDocument();

    cleanup();
    await openMainWindow({ platform: "darwin", fullScreen: true });
    expect(
      within(within(rail()).getByRole("button", { name: "Atlas home" })).getByRole("img", {
        name: "Atlas",
      }),
    ).toBeInTheDocument();

    cleanup();
    await openMainWindow({ platform: "win32" });
    expect(within(rail()).getByRole("img", { name: "Atlas" })).toBeInTheDocument();
  });

  it("if the frame around the page breaks, the whole window shows the crash card, not a blank", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const broken = {
      takeNavigation: async () => null,
      onNavigate: () => () => undefined,
      isFullScreen: () => Promise.reject(new Error("no window")),
      onFullScreen: () => {
        throw new Error("no window");
      },
      isShown: async () => true,
      onShown: () => () => undefined,
    };
    await openMainWindow({ bridge: { mainWindow: broken } });

    expect(await screen.findByText("Atlas hit a snag")).toBeInTheDocument();
  });

  it("one toast shows at a time, and Undo takes back what it says", async () => {
    const { user } = await openMainWindow();
    const undo = vi.fn();
    act(() => toast("Routine switched off."));
    act(() => toast("Routine deleted.", { action: { label: "Undo", onClick: undo } }));
    expect(statuses()).toEqual(["Routine deleted.Undo"]);

    await user.click(screen.getByRole("button", { name: "Undo: Routine deleted" }));
    expect(undo).toHaveBeenCalledOnce();
    expect(statuses()).toEqual([]);
  });

  it("a toast goes after a few seconds, and only then does what it promised", async () => {
    vi.useFakeTimers();
    await openMainWindow();
    const expired = vi.fn();
    act(() =>
      toast("Routine deleted.", { action: { label: "Undo", onClick: vi.fn() }, onExpire: expired }),
    );
    act(() => toast("Saved."));

    await act(() => vi.advanceTimersByTimeAsync(3300));
    expect(statuses()).toEqual([]);
    expect(expired).toHaveBeenCalledOnce();
    vi.useRealTimers();
  });

  it("Close notification dismisses a plain toast immediately", async () => {
    const { user } = await openMainWindow();
    act(() => toast("Saved."));
    expect(statuses()).toEqual(["Saved."]);

    await user.click(screen.getByRole("button", { name: "Close notification" }));
    expect(statuses()).toEqual([]);
  });

  it("Close notification hides a toast immediately while keeping its onExpire deadline", async () => {
    vi.useFakeTimers();
    await openMainWindow();
    const expired = vi.fn();
    act(() =>
      toast("Routine deleted.", { action: { label: "Undo", onClick: vi.fn() }, onExpire: expired }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Close notification" }));
    expect(statuses()).toEqual([]);
    expect(expired).not.toHaveBeenCalled();

    await act(() => vi.advanceTimersByTimeAsync(3300));
    expect(expired).toHaveBeenCalledOnce();
    vi.useRealTimers();
  });

  it("a page that breaks shows a calm card with Reload, and the rest of the window still works", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const broken = {
      takeNavigation: async () => null,
      onNavigate: () => () => undefined,
      get documents(): never {
        throw new Error("a malformed record");
      },
      get home(): never {
        throw new Error("a malformed record");
      },
    };
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openMainWindow({
      engine,
      sources: { documents: async () => broken as never },
    });

    expect(await screen.findByText("Atlas hit a snag")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Acme" }));
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toBeInTheDocument();
  });
});

function windowWidth(px: number) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.split(" and ").every((part) => {
      const [, kind, value] = /\((min|max)-width:\s*(\d+)px\)/.exec(part) ?? [];
      return kind === "min" ? px >= Number(value) : kind === "max" ? px <= Number(value) : false;
    }),
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

async function openWithAcme() {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
  const opened = await openMainWindow({ engine });
  await screen.findByRole("button", { name: "Acme" });
  return opened;
}

const page = (name: string) => within(rail()).getByRole("button", { name });
const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const breadcrumb = () => screen.getByRole("navigation", { name: "Breadcrumb" });

async function swipe(direction: -1 | 1) {
  act(() => {
    for (let i = 0; i < 4; i++) fireEvent.wheel(window, { deltaX: direction * 60, deltaY: 0 });
  });
  await new Promise((resolve) => setTimeout(resolve, SWIPE_GAP_MS + 10));
}

describe("a scrolled page has no line under the top bar", () => {
  it("draws no top edge on main, scrolled or at the top", async () => {
    await openMainWindow();
    const main = document.querySelector("main");
    if (!main) throw new Error("no main");
    main.scrollTop = 29;
    fireEvent.scroll(main);
    expect(main.className, "main draws no top border").not.toMatch(/(^|\s)border-t(\s|$)/);
    expect(document.querySelector("[data-scrolled]"), "nothing marks the page scrolled").toBeNull();
  });
});
