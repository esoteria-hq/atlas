// The user's sessions in the rail (ported from old Atlas's Shell `RailSessions`).
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { sayTurn } from "./fake-turn-states";
import { engineDoes, openSessionPage, said } from "./open-session";

const sessionsGroup = () => screen.getByRole("group", { name: "Chats" });
const row = (title: string) => within(sessionsGroup()).getByRole("button", { name: title });

describe("sessions in the rail", () => {
  it("lists the rep's sessions newest first, at most fifteen", async () => {
    const engine = new FakeEngine();
    for (let i = 1; i <= 17; i++) engine.seed(`s${i}`, [["rep", `Question ${i}`]], `Session ${i}`);
    await openSessionPage(engine);

    await waitFor(() =>
      expect(within(sessionsGroup()).getAllByRole("button", { name: /^Session/ })).toHaveLength(15),
    );
    const names = within(sessionsGroup())
      .getAllByRole("button", { name: /^Session/ })
      .map((button) => button.getAttribute("aria-label"));
    expect(names.slice(0, 2)).toEqual(["Session 17", "Session 16"]);
    expect(names).not.toContain("Session 2");
  });

  it("moves a chat Atlas wrote in by itself up once the engine says the chats changed", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    await openSessionPage(engine);
    const names = () =>
      within(sessionsGroup())
        .getAllByRole("button", { name: /^(Acme|Globex)/ })
        .map((button) => button.getAttribute("aria-label")?.split(",")[0]);
    await waitFor(() => expect(names()).toEqual(["Globex", "Acme"]));

    engine.stored.store("acme", "atlas", "Acme's renewal moved to April.");
    await engineDoes(() => engine.pages.changed(["chats"]));

    await waitFor(() => expect(names()).toEqual(["Acme", "Globex"]));
  });

  it("opens a session on the Session page, and Back returns to the one before", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme",
    );
    engine.seed(
      "globex",
      [
        ["rep", "And Globex?"],
        ["atlas", "Globex is stalled."],
      ],
      "Globex",
    );
    const { user } = await openSessionPage(engine);

    await user.click(await within(sessionsGroup()).findByRole("button", { name: "Acme" }));
    await waitFor(() =>
      expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]),
    );
    expect(row("Acme")).toHaveAttribute("aria-current", "page");

    await user.click(row("Globex"));
    await waitFor(() => expect(said()).toEqual(["youAnd Globex?", "atlasGlobex is stalled."]));

    await user.click(screen.getByRole("button", { name: "Back" }));
    await waitFor(() =>
      expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]),
    );
  });

  it("marks a session with a reply the user hasn't seen since they last had it open", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme",
    );
    await openSessionPage(engine);
    expect(
      await within(sessionsGroup()).findByRole("button", { name: "Acme" }),
    ).not.toHaveAccessibleDescription();

    cleanup();
    const run = engine.runElsewhere("acme", "Did the renewal move?");
    run.complete("It moved to April.");
    const { user } = await openSessionPage(engine);
    const acme = await within(sessionsGroup()).findByRole("button", {
      name: "Acme",
      description: "Something new",
    });

    await user.click(acme);
    await waitFor(() => expect(row("Acme")).not.toHaveAccessibleDescription());
  });

  it("New chat beside Chats opens a fresh chat, and the one before stays in the rail", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme",
    );
    const { user } = await openSessionPage(engine);
    await user.click(await within(sessionsGroup()).findByRole("button", { name: "Acme" }));
    await waitFor(() =>
      expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]),
    );

    await user.click(screen.getByRole("button", { name: "Start a new chat" }));

    await waitFor(() => expect(said()).toEqual([]));
    expect(screen.getByRole("heading", { level: 1, name: "New chat" })).toBeInTheDocument();
    expect(row("Acme")).not.toHaveAttribute("aria-current");
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "And Globex?{Enter}");
    await engine.nextRun();
    expect(said()[0]).toBe("youAnd Globex?");
  });

  it("counts a message Atlas sent as seen once it was on screen, though the user left before Atlas finished", async () => {
    const engine = new FakeEngine();
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Who is the best player?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => engine.title(run.sessionId, "Best player"));

    await engineDoes(() => run.send("Virat Kohli, for one-day cricket."));
    await waitFor(() => expect(said()).toContain("atlasVirat Kohli, for one-day cricket."));
    await user.click(row("Globex"));
    await waitFor(() => expect(said()).toEqual(["youAnd Globex?"]));
    await user.type(messageBox(), "Any news?{Enter}");
    await engine.nextRun();
    await waitFor(() => expect(said()).toContain("youAny news?"));

    expect(row("Best player")).not.toHaveAccessibleDescription();
  });

  it("marks a session new only once Atlas finishes its reply, its name in bold and no word", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme",
    );
    await openSessionPage(engine);
    await within(sessionsGroup()).findByRole("button", { name: "Acme" });

    cleanup();
    const run = engine.runElsewhere("acme", "Did the renewal move?");
    run.toolStart("call-1", "search_email");
    await openSessionPage(engine);
    expect(
      await within(sessionsGroup()).findByRole("button", { name: "Acme" }),
    ).not.toHaveAccessibleDescription();

    cleanup();
    run.complete("It moved to April.");
    await openSessionPage(engine);
    const acme = await within(sessionsGroup()).findByRole("button", {
      name: "Acme",
      description: "Something new",
    });
    expect(within(acme).getByText("Acme")).toHaveClass("font-bold");
    expect(acme.querySelector('[data-icon="pause"]')).toBeNull();
    expect(acme).toHaveTextContent(/^Acme$/);
  });

  it("names a chat New chat in muted ink until the model's name lands, which fades in", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(
      messageBox(),
      "Brief me on Acme before Thursday's renewal call with their new CFO{Enter}",
    );
    const run = await engine.nextRun();

    const unnamed = await within(sessionsGroup()).findByRole("button", { name: "New chat" });
    expect(within(unnamed).getByText("New chat")).toHaveClass("text-ink-3");
    expect(unnamed).not.toHaveTextContent(/Brief me/);

    await engineDoes(() => engine.title(run.sessionId, "Acme renewal call prep"));
    const named = within(row("Acme renewal call prep")).getByText("Acme renewal call prep");
    expect(named).not.toHaveClass("text-ink-3");
    expect(named).toHaveClass("animate-name-in", "motion-reduce:animate-none");
  });

  it("names its key Start a new chat, apart from a chat not yet named, though both read New chat", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "");
    await openSessionPage(engine);
    await within(sessionsGroup()).findByRole("button", { name: "New chat" });

    const rail = screen.getByRole("navigation", { name: "Atlas" });
    expect(within(rail).getAllByRole("button", { name: "New chat" })).toHaveLength(1);
    const key = within(rail).getByRole("button", { name: "Start a new chat" });
    expect(sessionsGroup().contains(key)).toBe(false);
    expect(key).toHaveAttribute("title", "New chat");
  });

  it("shows a chat named before it was listed without a fade", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme account health");
    await openSessionPage(engine);

    const acme = await within(sessionsGroup()).findByRole("button", {
      name: "Acme account health",
    });
    expect(within(acme).getByText("Acme account health")).not.toHaveClass("animate-name-in");
  });

  it("takes a chat's name that lands while the user is somewhere else", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "");
    await openSessionPage(engine);
    await within(sessionsGroup()).findByRole("button", { name: "New chat" });

    await engineDoes(() => engine.title("acme", "Acme account health"));

    expect(row("Acme account health")).toBeInTheDocument();
    expect(within(sessionsGroup()).queryByRole("button", { name: "New chat" })).toBeNull();
  });
});

describe("the rail's foot never moves, and a folded rail reaches the chats", () => {
  it("with fifteen chats only the chats scroll: the rail does not, and the foot stays in it", async () => {
    const engine = new FakeEngine();
    for (let i = 1; i <= 15; i++) engine.seed(`s${i}`, [["rep", `Question ${i}`]], `Session ${i}`);
    await openSessionPage(engine);
    await waitFor(() =>
      expect(within(sessionsGroup()).getAllByRole("button", { name: /^Session/ })).toHaveLength(15),
    );
    const nav = screen.getByRole("navigation", { name: "Atlas" });
    expect(nav).toHaveClass("overflow-hidden");
    expect(nav).not.toHaveClass("overflow-auto");
    const chats = sessionsGroup().closest("[data-rail-chats]");
    expect(chats).toHaveClass("min-h-0", "flex-1", "overflow-y-auto");
    expect(chats?.contains(screen.getByRole("button", { name: "Start a new chat" }))).toBe(false);
    const foot = nav.querySelector("[data-rail-foot]");
    expect(foot).toHaveClass("flex-none");
    expect(chats?.contains(foot ?? null)).toBe(false);
  });

  it("folded, one Chats mark opens New chat and the same rows, and Return opens a chat", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme renewal",
    );
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    const { user } = await openSessionPage(engine);
    await within(sessionsGroup()).findByRole("button", { name: "Acme renewal" });
    await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(screen.queryByRole("group", { name: "Chats" })).toBeNull();
    const mark = screen.getByRole("button", { name: /^Chats/ });
    expect(mark).toHaveAttribute("title", "Chats");
    mark.focus();
    await user.keyboard("{ArrowRight}");
    const menu = await screen.findByRole("menu", { name: "Chats" });
    const items = within(menu).getAllByRole("menuitem");
    expect(items.map((item) => item.textContent)).toEqual(["New chat", "Globex", "Acme renewal"]);
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("menu", { name: "Chats" })).toBeNull());
    expect(mark).toHaveFocus();
    await user.keyboard("{Enter}");
    const again = await screen.findByRole("menu", { name: "Chats" });
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}");
    expect(within(again).getByRole("menuitem", { name: "Acme renewal" })).toHaveFocus();
    await user.keyboard("{Enter}");
    await waitFor(() =>
      expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]),
    );
  });

  it("Escape closes folded Chats without stopping the waiting chat", async () => {
    const engine = new FakeEngine();
    engine.seed("picnic", [["rep", "List three things to pack for a picnic."]], "Picnic");
    const { user } = await openSessionPage(engine);
    await user.click(await within(sessionsGroup()).findByRole("button", { name: "Picnic" }));
    await engineDoes(() => sayTurn(engine, "picnic", { state: "held" }));
    expect(await screen.findByRole("button", { name: "Stop" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    const mark = screen.getByRole("button", { name: "Chats" });
    mark.focus();
    await user.keyboard("{Enter}");
    const menu = await screen.findByRole("menu", { name: "Chats" });
    const newChat = within(menu).getByRole("menuitem", { name: "New chat" });
    await waitFor(() => expect(newChat).toHaveFocus());

    await user.keyboard("{Escape}");

    expect(engine.paramsSent("session.interrupt")).toEqual([]);
    await waitFor(() => expect(mark).toHaveFocus());
    expect(screen.queryByRole("menu", { name: "Chats" })).toBeNull();
    expect(screen.getByRole("button", { name: "Stop" })).toBeEnabled();
    expect(said()).toEqual(["youList three things to pack for a picnic."]);
  });
});
