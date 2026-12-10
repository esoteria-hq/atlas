// The user's sessions: listed in the rail, started from Home, opened, renamed, found and deleted.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { MessageRole } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { fakeLayout, scrollPageTo } from "./fake-layout";
import { engineDoes, openSessionPage, said, sessionCalls, sessionLog } from "./open-session";

const group = () => screen.queryByRole("group", { name: "Chats" });
const listed = () =>
  [...(group()?.querySelectorAll("button[aria-label]") ?? [])]
    .map((button) => button.getAttribute("aria-label") ?? "")
    .filter((label) => !label.startsWith("More for "));
const session = (name: string) => within(group() as HTMLElement).getByRole("button", { name });
const menuItem = async (title: string, item: "Rename" | "Delete") => {
  const { default: userEvent } = await import("@testing-library/user-event");
  await userEvent.dblClick(screen.getByRole("button", { name: title }));
  await userEvent.click(await screen.findByRole("menuitem", { name: item }));
};

describe("sessions in the rail", () => {
  it("lists the rep's sessions, most recently active first, one not yet named as New chat", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme account health",
    );
    engine.seed("globex", [["rep", "Draft the Globex follow-up"]], "");
    engine.seed("initech", [["rep", "Who signs at Initech?"]], "Initech signer");

    await openSessionPage(engine);

    await waitFor(() =>
      expect(listed()).toEqual(["Initech signer", "New chat", "Acme account health"]),
    );
  });

  it("before the rep's first message, the rail has no sessions", async () => {
    const engine = new FakeEngine();
    await openSessionPage(engine);

    await waitFor(() => expect(engine.calls).toContain("session.list"));
    expect(group()).toBeNull();
  });

  it("opening a session shows all of it, and sending continues it", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in **March**."],
    ]);
    engine.seed("globex", [["rep", "Draft the Globex follow-up"]]);
    const { user, messageBox } = await openSessionPage(engine);

    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));

    await waitFor(() =>
      expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]),
    );
    expect(session("How is Acme doing?")).toHaveAttribute("aria-current", "page");
    await user.type(messageBox(), "Did the renewal move?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.complete("It moved to April."));

    expect(run.sessionId).toBe("acme");
    expect(sessionCalls(engine)).toEqual(["session.resume", "session.history", "prompt.submit"]);
    expect(said()).toEqual([
      "youHow is Acme doing?",
      "atlasAcme renews in March.",
      "youDid the renewal move?",
      "atlasIt moved to April.",
    ]);
    await waitFor(() =>
      expect(listed()).toEqual(["How is Acme doing?", "Draft the Globex follow-up"]),
    );
  });

  it("a long session opens at its newest messages, and the earlier ones come when asked", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "long",
      Array.from({ length: 130 }, (_, n): [MessageRole, string][] => [
        ["rep", `Question ${n}`],
        ["atlas", `Answer ${n}`],
      ]).flat(),
    );
    fakeLayout();
    const { user } = await openSessionPage(engine);
    const first = () => sessionLog().querySelector('article[aria-posinset="1"]');
    const earlier = () => screen.queryByRole("button", { name: "Show earlier messages" });

    await user.click(await screen.findByRole("button", { name: "Question 0" }));

    await waitFor(() => expect(said().at(-1)).toBe("atlasAnswer 129"));
    expect(said()).toHaveLength(40);
    expect(said()[0]).toBe("youQuestion 110");
    await user.click(earlier() as HTMLElement);
    await waitFor(() =>
      expect(within(sessionLog()).getByText("Answer 129").closest("article")).toHaveAttribute(
        "aria-setsize",
        "240",
      ),
    );
    await user.click(earlier() as HTMLElement);
    await waitFor(() =>
      expect(within(sessionLog()).getByText("Answer 129").closest("article")).toHaveAttribute(
        "aria-setsize",
        "260",
      ),
    );
    await waitFor(async () => {
      // eslint-disable-next-line tests/wait-reads-at-once -- the scroll is tried again with its check
      await scrollPageTo(0);
      expect(first()).toHaveTextContent("Question 0");
    });
    expect(earlier()).toBeNull();
  }, 15_000);

  it("opening another session shows only that session's messages", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]]);
    engine.seed("globex", [["rep", "Draft the Globex follow-up"]]);
    const { user } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(said()).toEqual(["youHow is Acme doing?"]));

    await user.click(session("Draft the Globex follow-up"));

    await waitFor(() => expect(said()).toEqual(["youDraft the Globex follow-up"]));
    expect(session("How is Acme doing?")).not.toHaveAttribute("aria-current");
  });

  it("going back to a chat shows it at once, and the engine's copy replaces it when it comes", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    engine.seed("globex", [["rep", "Draft the Globex follow-up"]]);
    const { user } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(said()).toHaveLength(2));
    await user.click(session("Draft the Globex follow-up"));
    await waitFor(() => expect(said()).toEqual(["youDraft the Globex follow-up"]));
    const history = engine.handlers["session.history"];
    const held: (() => void)[] = [];
    engine.handlers["session.history"] = (params, exchange) =>
      void held.push(() => history(params, exchange));
    engine.seed("acme", [
      ["rep", "Did it move?"],
      ["atlas", "It moved to April."],
    ]);

    await user.click(session("How is Acme doing?"));

    expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]);
    expect(screen.queryByText("Opening the session")).toBeNull();
    await waitFor(() => expect(held).toHaveLength(1));
    held[0]?.();
    await waitFor(() => expect(said()).toHaveLength(4));
    expect(said().slice(2)).toEqual(["youDid it move?", "atlasIt moved to April."]);
  });

  it("Home's ask box starts a fresh session, listed once its first message is sent", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    const { user, messageBox } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(said()).toHaveLength(2));

    await user.click(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Home",
      }),
    );
    expect(sessionCalls(engine)).toEqual(["session.resume", "session.history"]);
    await user.type(messageBox(), "Brief me on Initech{Enter}");
    const run = await engine.nextRun();
    expect(said()).toEqual(["youBrief me on Initech", "atlas"]);
    await waitFor(() => expect(listed()).toEqual(["New chat", "How is Acme doing?"]));
    expect(run.sessionId).not.toBe("acme");
    expect(sessionCalls(engine).slice(2)).toEqual(["session.create", "prompt.submit"]);
    expect(session("New chat")).toHaveAttribute("aria-current", "page");
  });

  it("a first message still goes to its own chat when New chat is pressed while that chat is made", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    const newChat = () =>
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Start a new chat",
      });
    await user.click(newChat());
    const create = engine.handlers["session.create"];
    const held: (() => void)[] = [];
    engine.handlers["session.create"] = (params, exchange) =>
      void held.push(() => create(params, exchange));

    await user.type(messageBox(), "Compare SQLite and Postgres{Enter}");
    await waitFor(() => expect(held).toHaveLength(1));
    await user.click(newChat());
    engine.handlers["session.create"] = create;
    await engineDoes(() => held[0]?.());

    await waitFor(() => expect(engine.calls).toContain("prompt.submit"));
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Compare SQLite and Postgres");
    expect(
      screen.queryByRole("log", { name: "Messages" })?.querySelector("article") ?? null,
    ).toBeNull();
    await waitFor(() => expect(listed()).toEqual(["New chat"]));
    expect(session("New chat")).not.toHaveAttribute("aria-current");

    await user.type(messageBox(), "Compare Redis and Memcached{Enter}");
    const second = await engine.nextRun();
    expect(second.prompt).toBe("Compare Redis and Memcached");
    expect(second.sessionId).not.toBe(run.sessionId);
  });

  it("opening a session Atlas is still answering shows the reply as it finishes", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    const run = engine.runElsewhere("acme", "Did the renewal move?");
    const { user, messageBox } = await openSessionPage(engine);

    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(said()).toHaveLength(4));
    expect(said().slice(2)).toEqual(["youDid the renewal move?", "atlas"]);
    await user.type(messageBox(), "And Globex?");
    expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();

    await engineDoes(() => run.delta("It moved "));
    await engineDoes(() => run.complete("It moved to April."));

    expect(said().at(-1)).toBe("atlasIt moved to April.");
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });
});

describe("session titles", () => {
  it("a session's title replaces New chat in the list as soon as the engine gives one", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]]);
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Brief me on Initech before Thursday{Enter}");
    const run = await engine.nextRun();
    await waitFor(() => expect(listed()).toEqual(["New chat", "How is Acme doing?"]));

    await engineDoes(() => engine.title(run.sessionId, "Initech brief for Thursday"));

    expect(listed()).toEqual(["Initech brief for Thursday", "How is Acme doing?"]);
    expect(session("Initech brief for Thursday")).toHaveAttribute("aria-current", "page");
  });

  it("a title that lands while the list is being read again stays, though that read left before it", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Brief me on Initech before Thursday{Enter}");
    const run = await engine.nextRun();
    await waitFor(() => expect(listed()).toEqual(["New chat"]));
    const list = engine.handlers["session.list"];
    let answerLate = () => {};
    const asked = new Promise<void>((heard) => {
      engine.handlers["session.list"] = (_params, { answer }) => {
        const sessions = structuredClone(engine.stored.listed());
        answerLate = () => answer({ sessions });
        engine.handlers["session.list"] = list;
        heard();
      };
    });

    await engineDoes(() => run.complete("Here is the brief."));
    await asked;
    await engineDoes(() => engine.title(run.sessionId, "Initech brief for Thursday"));
    await engineDoes(answerLate);

    expect(listed()).toEqual(["Initech brief for Thursday"]);
  });

  it("the rep renames a session in place, and the engine keeps the name", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme account health");
    engine.seed("globex", [["rep", "Draft the Globex follow-up"]]);
    const { user } = await openSessionPage(engine);
    await screen.findByRole("button", { name: "Acme account health" });

    await menuItem("Acme account health", "Rename");
    const field = screen.getByRole("textbox", { name: "Rename Acme account health" });
    expect(field).toHaveValue("Acme account health");
    expect(field).toHaveFocus();
    await user.clear(field);
    await user.type(field, "Acme Q4 renewal{Enter}");

    await waitFor(() =>
      expect(listed()).toEqual(["Draft the Globex follow-up", "Acme Q4 renewal"]),
    );
    expect(engine.renames).toEqual([{ session_id: "acme", title: "Acme Q4 renewal" }]);
    expect(screen.queryByRole("textbox", { name: "Rename Acme account health" })).toBeNull();
  });

  it("leaving the rename field renames, as Enter does", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openSessionPage(engine);
    await screen.findByRole("button", { name: "Acme" });

    await menuItem("Acme", "Rename");
    const field = screen.getByRole("textbox", { name: "Rename Acme" });
    await user.clear(field);
    await user.type(field, "Acme renewal");
    await user.click(document.body);

    await waitFor(() => expect(listed()).toEqual(["Acme renewal"]));
    expect(engine.renames).toEqual([{ session_id: "acme", title: "Acme renewal" }]);
  });

  it.each([
    ["while its menu is open", true],
    ["once its rename field is open", false],
  ])(
    "the chat a double-click opens arriving %s leaves the rename field focus",
    async (_, early) => {
      const engine = new FakeEngine();
      engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
      const { user } = await openSessionPage(engine);
      await screen.findByRole("button", { name: "Acme" });
      const frames = new Map<number, FrameRequestCallback>();
      let asked = 0;
      const ask = vi.spyOn(window, "requestAnimationFrame").mockImplementation((run) => {
        frames.set(++asked, run);
        return asked;
      });
      const cancel = vi
        .spyOn(window, "cancelAnimationFrame")
        .mockImplementation((id) => void frames.delete(id));
      const arrive = () => {
        const held = [...frames.values()];
        frames.clear();
        act(() => held.forEach((run) => run(performance.now())));
      };

      try {
        await user.dblClick(screen.getByRole("button", { name: "Acme" }));
        if (early) arrive();
        await user.click(await screen.findByRole("menuitem", { name: "Rename" }));
      } finally {
        ask.mockRestore();
        cancel.mockRestore();
      }
      arrive();

      expect(screen.getByRole("textbox", { name: "Rename Acme" })).toHaveFocus();
    },
  );

  it("Escape leaves a rename without changing anything", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]]);
    const { user } = await openSessionPage(engine);
    await screen.findByRole("button", { name: "How is Acme doing?" });

    await menuItem("How is Acme doing?", "Rename");
    await user.type(
      screen.getByRole("textbox", { name: "Rename How is Acme doing?" }),
      " later{Escape}",
    );

    expect(listed()).toEqual(["How is Acme doing?"]);
    expect(engine.renames).toEqual([]);
  });

  it("Escape from Rename keeps the original chat in the Tab order", async () => {
    const engine = new FakeEngine();
    engine.seed("older", [["rep", "An earlier request"]], "Earlier chat");
    engine.seed("renewal", [["rep", "Check the renewal"]], "Renewal chat");
    const { user } = await openSessionPage(engine);
    await screen.findByRole("button", { name: "Renewal chat" });
    const start = screen.getByRole("button", { name: "Start a new chat" });
    const tabFromStart = async () => {
      for (let press = 0; press < 30 && document.activeElement !== start; press++) {
        await user.tab();
      }
      expect(start).toHaveFocus();
      await user.tab();
      expect(session("Renewal chat")).toHaveFocus();
    };

    await tabFromStart();
    await user.keyboard("{Shift>}{F10}{/Shift}");
    expect(await screen.findByRole("menuitem", { name: "Pin" })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: "Rename" })).toHaveFocus();
    await user.keyboard("{Enter}");
    const field = screen.getByRole("textbox", { name: "Rename Renewal chat" });
    expect(field).toHaveFocus();
    await user.clear(field);
    await user.keyboard("Discard this title{Escape}");

    expect(listed()).toEqual(["Renewal chat", "Earlier chat"]);
    expect(engine.renames).toEqual([]);
    await tabFromStart();
    await user.tab();
    await user.tab({ shift: true });
    expect(session("Renewal chat")).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(await screen.findByText("Check the renewal")).toBeInTheDocument();
  });
});

const searchBox = () => screen.getByRole("combobox", { name: "Search" });
const results = () => screen.getByRole("listbox", { name: "Results" });
const found = () =>
  within(results())
    .queryAllByRole("option")
    .filter((option) => option.getAttribute("data-group") === "Sessions")
    .map((option) => option.querySelector("[data-label]")?.textContent);

describe("finding sessions in ⌘K", () => {
  it("the rep finds sessions by words in them, each with the words it matched, and opens one", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    engine.seed("globex", [["rep", "Draft the Globex follow-up"]]);
    engine.seed(
      "initech",
      [
        ["rep", "Who signs at Initech?"],
        ["atlas", "Their CFO. The renewal is in May."],
      ],
      "Initech signer",
    );
    const { user } = await openSessionPage(engine);
    await screen.findByRole("button", { name: "Initech signer" });

    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(searchBox(), "renew");

    await waitFor(() => expect(found()).toEqual(["Initech signer", "How is Acme doing?"]));
    const initech = within(results()).getByRole("option", { name: /Initech signer/ });
    expect(initech).toHaveTextContent("Their CFO. The renewal is in May.");
    expect(within(initech).getByText("renew", { selector: "mark" })).toBeInTheDocument();
    expect(engine.searches).toContain("renew");

    await user.click(within(results()).getByRole("option", { name: /How is Acme doing\?/ }));
    await waitFor(() =>
      expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]),
    );
  });

  it("offers only to ask Atlas when nothing matches, and clearing brings the recent chats back", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]]);
    const { user } = await openSessionPage(engine);
    await screen.findByRole("button", { name: "How is Acme doing?" });

    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(searchBox(), "Umbrella");
    await waitFor(() => expect(engine.searches).toContain("Umbrella"));
    expect(within(results()).getAllByRole("option")).toHaveLength(1);
    expect(within(results()).getByRole("option", { name: /^Ask Atlas: “Umbrella”/ })).toBeVisible();

    await user.clear(searchBox());

    expect(
      within(results()).getByRole("option", { name: /How is Acme doing\?/ }),
    ).toBeInTheDocument();
  });
});

describe("a session's earlier messages", () => {
  it("are read once, however often Show earlier is pressed while they come", async () => {
    const engine = new FakeEngine();
    const turns = Array.from({ length: 25 }, (_, n): [MessageRole, string][] => [
      ["rep", `Question ${n}`],
      ["atlas", `Answer ${n}`],
    ]).flat();
    engine.seed("acme", turns, "Acme");
    const history = engine.handlers["session.history"];
    const held: (() => void)[] = [];
    engine.handlers["session.history"] = (params, reply) => {
      if (params.before == null) history(params, reply);
      else held.push(() => history(params, reply));
    };
    const { user } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "Acme" }));
    await within(sessionLog()).findByText("Answer 24");

    const earlier = within(sessionLog()).getByRole("button", { name: "Show earlier messages" });
    await user.click(earlier);
    await user.click(earlier);
    await engineDoes(() => held.forEach((answer) => answer()));

    expect(await within(sessionLog()).findByText("Question 0")).toBeInTheDocument();
    expect(held).toHaveLength(1);
  });
});

describe("deleting a session", () => {
  it("the rep deletes a session once they confirm, and it leaves the list", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]]);
    engine.seed("globex", [["rep", "Draft the Globex follow-up"]]);
    const { user } = await openSessionPage(engine);
    await screen.findByRole("button", { name: "How is Acme doing?" });

    await menuItem("How is Acme doing?", "Delete");
    expect(screen.getByRole("alertdialog", { name: "Delete this chat?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete chat" })).toHaveAttribute(
      "data-variant",
      "sever",
    );
    await user.click(screen.getByRole("button", { name: "Keep it" }));
    expect(listed()).toEqual(["Draft the Globex follow-up", "How is Acme doing?"]);

    await user.pointer({
      keys: "[MouseRight]",
      target: screen.getByRole("button", { name: "How is Acme doing?" }),
    });
    const deleteItem = await screen.findByRole("menuitem", { name: "Delete" });
    expect(deleteItem.className).toContain("text-warn");
    await user.click(deleteItem);
    await user.click(screen.getByRole("button", { name: "Delete chat" }));

    await waitFor(() => expect(listed()).toEqual(["Draft the Globex follow-up"]));
    expect(engine.calls.filter((method) => method === "session.delete")).toHaveLength(1);
  });

  it("deleting the open session takes the rep Home", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    const { user } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(said()).toHaveLength(2));

    await menuItem("How is Acme doing?", "Delete");
    await user.click(screen.getByRole("button", { name: "Delete chat" }));

    await waitFor(() =>
      expect(
        within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
          name: "Home",
        }),
      ).toHaveAttribute("aria-current", "page"),
    );
    expect(group()).toBeNull();
  });

  it("a deleted open chat is never read again", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    const { user } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(said()).toHaveLength(2));

    await menuItem("How is Acme doing?", "Delete");
    const before = engine.requests.length;
    await user.click(screen.getByRole("button", { name: "Delete chat" }));
    await waitFor(() => expect(group()).toBeNull());
    await engineDoes(() => undefined);

    const after = engine.requests
      .slice(before)
      .filter((request) => JSON.stringify(request.params ?? {}).includes("acme"))
      .map((request) => request.method);
    expect(after).toEqual(["session.delete"]);
  });

  it("a session Atlas is still answering stays, and a toast says why", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]]);
    engine.runElsewhere("acme", "Did the renewal move?");
    const { user } = await openSessionPage(engine);
    await screen.findByRole("button", { name: "How is Acme doing?" });

    await menuItem("How is Acme doing?", "Delete");
    await user.click(screen.getByRole("button", { name: "Delete chat" }));

    expect(
      await screen.findByText(/Atlas couldn't delete this session\. Atlas is still answering/),
    ).toBeInTheDocument();
    expect(listed()).toEqual(["How is Acme doing?"]);
  });
});

describe("a chat's own menu in the rail", () => {
  async function withAcme() {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]]);
    const page = await openSessionPage(engine);
    const row = await screen.findByRole("button", { name: "How is Acme doing?" });
    return { ...page, row };
  }

  it("shows no ⋯ key on the row", async () => {
    await withAcme();
    expect(screen.queryByRole("button", { name: /^More for / })).not.toBeInTheDocument();
  });

  it("opens Rename and Delete on a right-click", async () => {
    const { user, row } = await withAcme();
    await user.pointer({ keys: "[MouseRight]", target: row });
    expect(await screen.findByRole("menuitem", { name: "Rename" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Delete" })).toBeInTheDocument();
  });

  it("opens Rename and Delete from the keyboard's Shift-F10", async () => {
    const { user, row } = await withAcme();
    row.focus();
    await user.keyboard("{Shift>}{F10}{/Shift}");
    expect(await screen.findByRole("menuitem", { name: "Rename" })).toBeInTheDocument();
  });
});
