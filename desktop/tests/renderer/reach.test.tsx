// Reaching for Atlas: up in the sky over every page, and the page's box put away until the user
// presses the orb, types a letter the page has no use for, or pulls down on Home.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { revealRow } from "../../src/renderer/app/shell/reveal-row";
import { $perch } from "../../src/renderer/components/orb/orb-air";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, orb, railTo, reachAtlas } from "./open-main-window";

const home = () => screen.queryByRole("textbox", { name: "Ask Atlas" });
const work = () => screen.queryByRole("textbox", { name: "Ask Atlas about your work" });
const search = () => screen.queryByRole("combobox", { name: "Search" });
const seatOf = () => orb().closest<HTMLElement>("[data-orb-seat]")?.dataset.orbSeat;
/** Nothing holds the keyboard, as on a page just come to. */
const rest = () => act(() => (document.activeElement as HTMLElement | null)?.blur());

afterEach(() => {
  act(() => $perch.set(null));
  vi.restoreAllMocks();
});

describe("the page's box", () => {
  it("is put away while Atlas is the sun, and nothing in it can be reached", async () => {
    await openMainWindow();
    expect(seatOf()).toBe("sun");
    expect(home()).toBeNull();
    expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
  });

  it("opens at a press on the orb, with Atlas and the cursor in it", async () => {
    const { user } = await openMainWindow();
    await user.click(orb());
    expect(home()).toHaveFocus();
    await waitFor(() => expect(seatOf()).toBe("box"));
    expect(orb().closest("form")).toBe(home()?.closest("form"));
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it.each(["{Enter}", " "])("opens at %j on the orb, typing nothing in it", async (key) => {
    const { user } = await openMainWindow();
    act(() => orb().focus());
    await user.keyboard(key);
    expect(home()).toHaveFocus();
    expect(home()).toHaveValue("");
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("opens at a letter typed with nothing in hand, which lands in it", async () => {
    const { user } = await openMainWindow();
    rest();
    await user.keyboard("when does Acme renew");
    expect(home()).toHaveValue("when does Acme renew");
    expect(home()).toHaveFocus();
  });

  it("starts a word of its own after a draft left in it, with the cursor at the end", async () => {
    const { user } = await openMainWindow();
    rest();
    await user.keyboard("hello there");
    const box = home() as HTMLTextAreaElement;
    act(() => box.setSelectionRange(3, 3));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(home()).toBeNull());
    rest();
    await user.keyboard("how are you");
    expect(home()).toHaveValue("hello there how are you");
    expect(box.selectionStart).toBe("hello there how are you".length);
  });

  it("opens at a pull down on Home, not at a scroll or a nudge", async () => {
    await openMainWindow();
    const hour = document.querySelector("[data-home-head]") as HTMLElement;
    fireEvent.wheel(hour, { deltaY: 200 });
    fireEvent.wheel(hour, { deltaY: -40 });
    expect(home()).toBeNull();
    for (let pull = 0; pull < 4; pull++) fireEvent.wheel(hour, { deltaY: -40 });
    expect(home()).toHaveFocus();
  });

  it("opens at the arrow up out of what Home lists under it", async () => {
    const engine = new FakeEngine();
    atlasWork(engine, "globex", {
      title: "Globex renewed for another year",
      communication: "Nothing new was asked.",
      own_work: true,
    });
    const { user } = await openMainWindow({ engine });
    const leaf = await screen.findByRole("button", { name: /^Globex renewed/ });
    act(() => leaf.focus());
    await user.keyboard("{ArrowUp}");
    expect(home()).toHaveFocus();
  });

  it("opens for a link that leads to it", async () => {
    await openMainWindow();
    act(() => revealRow("ask"));
    await waitFor(() => expect(home()).toBeVisible());
    expect(home()).toHaveAttribute("data-ui-marked");
  });

  it("is each page's own, and is put away as the user leaves", async () => {
    const { user } = await openMainWindow();
    reachAtlas();
    expect(home()).toBeVisible();
    await railTo(user, "Work");
    await screen.findByRole("heading", { level: 1, name: "Work" });
    expect(work()).toBeNull();
    expect(home()).toBeNull();
    reachAtlas();
    expect(work()).toHaveFocus();
    await railTo(user, "Home");
    await waitFor(() => expect(work()).toBeNull());
    expect(home()).toBeNull();
    await waitFor(() => expect(seatOf()).toBe("sun"));
  });
});

describe("putting it away", () => {
  it("Escape does, the page has the keyboard, and what was typed is there next time", async () => {
    const { user } = await openMainWindow();
    reachAtlas();
    await user.type(home() as HTMLElement, "draft the renewal");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(home()).toBeNull());
    expect(screen.getByRole("main")).toHaveFocus();
    await waitFor(() => expect(seatOf()).toBe("sun"));
    reachAtlas();
    expect(home()).toHaveValue("draft the renewal");
  });

  it("a press elsewhere does while it is empty, and leaves it with words in it", async () => {
    const { user } = await openMainWindow();
    const hour = document.querySelector("[data-home-head]") as HTMLElement;
    reachAtlas();
    fireEvent.pointerDown(home() as HTMLElement);
    expect(home()).toBeVisible();
    fireEvent.pointerDown(hour);
    await waitFor(() => expect(home()).toBeNull());

    reachAtlas();
    await user.type(home() as HTMLElement, "draft");
    fireEvent.pointerDown(hour);
    await act(() => new Promise((done) => setTimeout(done, 250)));
    expect(home()).toHaveValue("draft");
  });
});

describe("what a letter is not", () => {
  it("one with a key held, a space or a slash", async () => {
    const { user } = await openMainWindow();
    rest();
    await user.keyboard("{Control>}j{/Control}{Alt>}j{/Alt} /");
    expect(home()).toBeNull();
    expect(search()).toBeNull();
  });

  it("one typed in a window over the page", async () => {
    const { user } = await openMainWindow();
    await user.keyboard("{Meta>}k{/Meta}");
    await user.keyboard("acme");
    expect(search()).toHaveValue("acme");
    await user.keyboard("{Escape}{Escape}");
    await waitFor(() => expect(search()).toBeNull());
    expect(home()).toBeNull();
  });

  it("one the open question takes, once the user is in its card", async () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "pricing",
      { title: "Pricing work", needs_you: true },
      { status: "waiting", wait_reason: "answer" },
    );
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q",
        questions: [
          {
            question: "Which price list?",
            options: ["This year's", "Last year's"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
      });
    const answered: unknown[] = [];
    engine.handlers["task.answer"] = (params, { answer }) => {
      answered.push(params.text);
      answer({ accepted: true });
    };
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const card = await screen.findByRole("region", { name: "Which price list?" });
    const second = await within(card).findByRole("button", { name: "Last year's" });
    await act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));
    act(() => second.focus());

    await user.keyboard("b");

    await waitFor(() => expect(answered).toEqual(["Last year's"]));
    expect(search()).toBeNull();
  });
});

describe("a page with no box of its own", () => {
  const openPlugins = async () => {
    const page = await openMainWindow();
    await railTo(page.user, "Plugins");
    await screen.findByRole("heading", { level: 1, name: "Plugins" });
    await act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));
    rest();
    return page;
  };

  it("opens Search or ask at a press on the orb, and gives the orb its place back", async () => {
    const { user } = await openPlugins();
    await user.click(orb());
    expect(await screen.findByRole("combobox", { name: "Search" })).toHaveFocus();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(search()).toBeNull());
    await waitFor(() => expect(seatOf()).toBe("sun"));
  });

  it("opens it at a letter, which lands in it", async () => {
    const { user } = await openPlugins();
    await user.keyboard("a");
    expect(await screen.findByRole("combobox", { name: "Search" })).toHaveValue("a");
  });

  it("says so beside the sun, where a page with a box says what that is for", async () => {
    const { user } = await openPlugins();
    const beside = () => within(document.querySelector("[data-atlas-sun]") as HTMLElement);
    await user.click(beside().getByRole("button", { name: /^Search or ask/ }));
    expect(await screen.findByRole("combobox", { name: "Search" })).toHaveFocus();
    await user.keyboard("{Escape}");
    await railTo(user, "Work");
    await waitFor(() =>
      expect(beside().queryByRole("button", { name: /^Search or ask/ })).toBeNull(),
    );
  });
});

describe("carried", () => {
  it("carried to a thing and set down, asks about that thing", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    const main = screen.getByRole("main");
    const card = document.createElement("article");
    card.innerHTML = "<span aria-hidden='true'><b>PS</b></span><h3>Priya Shah</h3>";
    main.append(card);
    vi.spyOn(document, "elementFromPoint").mockReturnValue(card);
    fireEvent.pointerDown(orb(), { button: 0, clientX: 10, clientY: 10 });
    fireEvent.pointerMove(window, { clientX: 12, clientY: 11 });
    expect(card).not.toHaveAttribute("data-orb-over");
    fireEvent.pointerMove(window, { clientX: 90, clientY: 80 });
    expect(card).toHaveAttribute("data-orb-over");
    expect(await screen.findByText("Ask about Priya Shah")).toBeInTheDocument();
    fireEvent.pointerUp(window, { clientX: 90, clientY: 80 });
    expect(await screen.findByRole("combobox", { name: "Ask Atlas" })).toHaveValue(
      "About “Priya Shah”: ",
    );
    expect(card).not.toHaveAttribute("data-orb-over");
    card.remove();
  });

  it("carried and let go with Escape, asks nothing", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    vi.spyOn(document, "elementFromPoint").mockReturnValue(screen.getByRole("main"));
    fireEvent.pointerDown(orb(), { button: 0, clientX: 10, clientY: 10 });
    fireEvent.pointerMove(window, { clientX: 90, clientY: 80 });
    expect(document.documentElement).toHaveAttribute("data-orb-held");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(document.documentElement).not.toHaveAttribute("data-orb-held");
    fireEvent.pointerUp(window);
    expect(screen.queryByRole("combobox")).toBeNull();
    await waitFor(() => expect(seatOf()).toBe("sun"));
  });
});

describe("set down in the open", () => {
  /** The orb pulled out of the sky and let go at a point of the window, over nothing. */
  const setDown = (x: number, y: number) => {
    fireEvent.pointerDown(orb(), { button: 0, clientX: 10, clientY: 10 });
    fireEvent.pointerMove(window, { clientX: x, clientY: y });
    fireEvent.pointerUp(window, { clientX: x, clientY: y });
  };
  beforeEach(() => vi.spyOn(document, "elementFromPoint").mockReturnValue(null));

  it("Atlas stays there from page to page, and is reached there", async () => {
    const { user } = await openMainWindow();
    setDown(500, 400);
    await waitFor(() => expect(seatOf()).toBe("perch"));
    expect($perch.get()).toEqual({ x: 500 / innerWidth, y: 400 / innerHeight });
    await railTo(user, "Work");
    await screen.findByRole("heading", { level: 1, name: "Work" });
    expect(seatOf()).toBe("perch");
    reachAtlas();
    expect(work()).toHaveFocus();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(seatOf()).toBe("perch"));
  });

  it("goes back to the sky with a second press, or set down by the sun", async () => {
    await openMainWindow();
    setDown(500, 400);
    await waitFor(() => expect(seatOf()).toBe("perch"));
    fireEvent.doubleClick(orb());
    await waitFor(() => expect(seatOf()).toBe("sun"));

    setDown(500, 400);
    await waitFor(() => expect(seatOf()).toBe("perch"));
    const sky = document.querySelector<HTMLElement>('[data-orb-seat="sun"]') as HTMLElement;
    vi.spyOn(sky, "getBoundingClientRect").mockReturnValue(new DOMRect(280, 30, 40, 40));
    setDown(330, 80);
    await waitFor(() => expect($perch.get()).toBeNull());
    await waitFor(() => expect(seatOf()).toBe("sun"));
  });
});

it("keeps the words left in a page's box for when the user comes back", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  for (const page of ["Work", "Routines"]) {
    await railTo(user, page);
    reachAtlas();
    await user.keyboard("a draft");
    await user.keyboard("{Escape}");
    await railTo(user, "People");
    await railTo(user, page);
    reachAtlas();
    expect(document.activeElement).toHaveValue("a draft");
    await user.clear(document.activeElement as HTMLElement);
    await user.keyboard("{Escape}");
  }
});
