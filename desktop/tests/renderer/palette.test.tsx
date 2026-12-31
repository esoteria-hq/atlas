// ⌘K (old Atlas's Palette).
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CodeSessionView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openSessionPage, said, sessionLog } from "./open-session";

const palette = () => screen.getByRole("dialog", { name: "Search" });
const results = () => within(palette()).getByRole("listbox", { name: "Results" });

describe("⌘K", () => {
  it("Up and Down move the highlight, Enter picks it, and Escape closes without going Back", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    const { user } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "Acme" }));

    await user.keyboard("{Meta>}k{/Meta}");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Search" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Acme");

    await user.keyboard("{Meta>}k{/Meta}");
    expect(within(palette()).getByRole("combobox", { name: "Search" })).toHaveAttribute(
      "placeholder",
      "Search or ask",
    );
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "glo");
    await waitFor(() => expect(engine.searches).toContain("glo"));
    expect(within(results()).getByRole("option", { selected: true })).toHaveTextContent("Globex");
    await user.keyboard("{ArrowDown}");
    expect(within(results()).getByRole("option", { selected: true })).toHaveTextContent(
      "Ask Atlas: “glo”",
    );
    await user.keyboard("{ArrowUp}{Enter}");
    await waitFor(() => expect(said()).toEqual(["youAnd Globex?"]));
  });

  it("opens from any page with the pages to go to, and closes with Escape", async () => {
    const { user } = await openSessionPage(new FakeEngine());
    await user.keyboard("{Meta>}k{/Meta}");

    expect(within(results()).getByRole("option", { name: /Home/ })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Search" })).not.toBeInTheDocument();
  });

  it("never offers what Atlas keeps to itself: its skills and the LLM wiki", async () => {
    const { user } = await openSessionPage(new FakeEngine());
    expect(screen.getByRole("button", { name: "People" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Skills" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "LLM wiki" })).not.toBeInTheDocument();

    await user.keyboard("{Meta>}k{/Meta}");
    for (const words of ["skill", "wiki"]) {
      await user.clear(within(palette()).getByRole("combobox", { name: "Search" }));
      await user.type(within(palette()).getByRole("combobox", { name: "Search" }), words);
      expect(within(results()).queryByRole("option", { name: /^(Skills|LLM wiki)/ })).toBeNull();
    }
  });

  it("lists a chat not yet named as New chat, found by its first message", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "");
    const { user } = await openSessionPage(engine);
    const chats = screen.getByRole("group", { name: "Chats" });
    await within(chats).findByRole("button", { name: "New chat" });

    await user.click(screen.getByRole("button", { name: "Search or ask" }));
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "how is acme");

    expect(within(results()).getByRole("option", { selected: true })).toHaveTextContent(
      /^New chat/,
    );
    await user.keyboard("{Enter}");
    await waitFor(() => expect(said()).toEqual(["youHow is Acme doing?"]));
  });

  it("finds a session by its title and opens it", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme account health",
    );
    const { user } = await openSessionPage(engine);
    await screen.findByRole("button", { name: "Acme account health" });

    await user.click(screen.getByRole("button", { name: "Search or ask" }));
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "acme");
    await user.keyboard("{Enter}");

    await waitFor(() =>
      expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]),
    );
    expect(screen.queryByRole("dialog", { name: "Search" })).not.toBeInTheDocument();
  });

  it("finds a session by words said in it, showing the words it matched", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "When does the renewal land?"],
        ["atlas", "In March."],
      ],
      "Acme",
    );
    const { user } = await openSessionPage(engine);
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "renewal");

    const hit = await within(results()).findByRole("option", { name: /Acme/ });
    expect(hit).toHaveTextContent("When does the renewal land?");
    await user.click(hit);
    await waitFor(() => expect(said()).toHaveLength(2));
  });

  it("asks Atlas what was typed, in a new session", async () => {
    const engine = new FakeEngine();
    const { user } = await openSessionPage(engine);
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(
      within(palette()).getByRole("combobox", { name: "Search" }),
      "Draft a note to Acme",
    );
    await user.click(
      within(results()).getByRole("option", { name: /^Ask Atlas: “Draft a note to Acme”/ }),
    );

    const run = await engine.nextRun();
    expect(run.prompt).toBe("Draft a note to Acme");
    expect(within(sessionLog()).getByText("Draft a note to Acme")).toBeInTheDocument();
  });

  it("renders entity icons on options and clears the query with the clear button", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openSessionPage(engine);
    await user.keyboard("{Meta>}k{/Meta}");

    const input = within(palette()).getByRole("combobox", { name: "Search" });
    await user.type(input, "acme");
    const options = within(results()).getAllByRole("option");
    expect(options.length).toBeGreaterThan(0);
    for (const option of options) expect(option.querySelector("svg")).not.toBeNull();

    await user.click(within(palette()).getByRole("button", { name: "Clear search" }));
    expect(input).toHaveValue("");
  });

  it("switches scopes with tabs and arrow keys when the search box is empty", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openSessionPage(engine);
    await user.keyboard("{Meta>}k{/Meta}");

    // The kinds are asked for: the box opens as a field and what it finds.
    expect(within(palette()).queryByRole("tablist")).toBeNull();
    await user.click(within(palette()).getByRole("button", { name: "Filters" }));
    const tabs = within(palette()).getByRole("tablist", { name: "Search scope" });
    expect(within(tabs).getByRole("tab", { name: "All" })).toHaveAttribute("aria-selected", "true");

    await user.keyboard("{ArrowRight}");
    expect(within(tabs).getByRole("tab", { name: /^Needs you/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    await user.click(within(tabs).getByRole("tab", { name: "Chats" }));
    expect(within(tabs).getByRole("tab", { name: "Chats" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(within(results()).getByRole("option", { name: /Acme/ })).toBeInTheDocument();
  });

  it("toggles Ask Atlas compose mode with Tab and submits on Enter", async () => {
    const engine = new FakeEngine();
    const { user } = await openSessionPage(engine);
    await user.keyboard("{Meta>}k{/Meta}");

    await user.keyboard("{Tab}");
    const input = within(palette()).getByRole("combobox", { name: "Ask Atlas" });
    await user.type(input, "Summarize my morning{Enter}");

    const run = await engine.nextRun();
    expect(run.prompt).toBe("Summarize my morning");
    expect(screen.queryByRole("dialog", { name: "Search" })).not.toBeInTheDocument();
  });

  it("opens row actions with Alt+Enter and sends the row to Ask Atlas", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openSessionPage(engine);
    await user.keyboard("{Meta>}k{/Meta}");

    await user.keyboard("{Alt>}{Enter}{/Alt}");
    const menu = within(palette()).getByRole("menu", { name: "Row actions" });
    await user.click(within(menu).getByRole("menuitem", { name: /Ask Atlas about this/ }));

    const input = within(palette()).getByRole("combobox", { name: "Ask Atlas" });
    expect(input).toHaveValue("About “Acme”: ");
  });

  it("toggles filters with / and filters results cleanly", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openSessionPage(engine);
    await user.keyboard("{Meta>}k{/Meta}");

    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "/");
    const todayBtn = within(palette()).getByRole("button", { name: "Today" });
    await user.click(todayBtn);
    expect(within(palette()).getByRole("button", { name: "Remove filter" })).toBeInTheDocument();

    await user.click(within(palette()).getByRole("button", { name: "Remove filter" }));
    expect(within(palette()).queryByRole("button", { name: "Remove filter" })).toBeNull();
  });

  it("finds teammates under Team scope and keeps teammate chats out of Chats", async () => {
    const engine = new FakeEngine();
    const primary = engine.teammates.teammates[0];
    if (!primary) throw new Error("expected Primary teammate");
    engine.teammates.teammates.push({
      ...primary,
      id: "tm_juon",
      name: "juon",
      label: "ops",
      description: "Morning schedule briefings",
      is_primary: false,
      session_id: "session-juon",
    });
    engine.seed("session-juon", [["rep", "Send morning briefing"]], "Daily 9am briefing");
    const juonSession = engine.stored.get("session-juon");
    if (juonSession) juonSession.teammateId = "tm_juon";
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openSessionPage(engine);

    await user.keyboard("{Meta>}k{/Meta}");
    // The kinds are asked for: the box opens as a field and what it finds.
    expect(within(palette()).queryByRole("tablist")).toBeNull();
    await user.click(within(palette()).getByRole("button", { name: "Filters" }));
    const tabs = within(palette()).getByRole("tablist", { name: "Search scope" });
    await user.click(within(tabs).getByRole("tab", { name: "Team" }));
    expect(within(results()).getByRole("option", { name: /Primary/ })).toBeInTheDocument();
    expect(within(results()).getByRole("option", { name: /juon/ })).toHaveTextContent(
      "Morning schedule briefings",
    );

    await user.click(within(tabs).getByRole("tab", { name: "Chats" }));
    expect(within(results()).getByRole("option", { name: /Acme/ })).toBeInTheDocument();
    expect(within(results()).queryByRole("option", { name: /Daily 9am briefing/ })).toBeNull();

    await user.click(within(tabs).getByRole("tab", { name: "All" }));
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "juon");
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("heading", { level: 1, name: "juon" })).toBeInTheDocument();
  });

  it("finds code threads and repos under Code scope and keeps code threads out of Chats", async () => {
    const engine = new FakeEngine();
    engine.seed("code-1", [["rep", "Fix waveform bars"]], "Fix waveform bars");
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const bound: CodeSessionView[] = [
      {
        session_id: "code-1",
        workspace_root: "/work/atlas",
        repo: "esoteria/atlas",
        branch: "feat/wave",
        approval_mode: "ask",
        title: "Fix waveform bars",
      },
      {
        session_id: "code-2",
        workspace_root: "/work/web",
        repo: "esoteria/web",
        branch: "main",
        approval_mode: "ask",
        title: "",
      },
    ];
    engine.handlers["session.list"] = (_params, { answer }) =>
      answer({
        sessions: engine.stored.listed().map((entry) => ({
          ...entry,
          code: entry.id === "code-1" ? { workspace: "/work/atlas", branch: "feat/wave" } : null,
        })),
      });
    engine.handlers["code_session.list"] = (_params, { answer }) => answer({ sessions: bound });
    engine.handlers["code_git.repos"] = (_params, { answer }) =>
      answer({
        repos: [{ name: "atlas-docs", path: "/work/atlas-docs", branch: "main" }],
      });

    const { user } = await openSessionPage(engine);
    await user.keyboard("{Meta>}k{/Meta}");
    // The kinds are asked for: the box opens as a field and what it finds.
    expect(within(palette()).queryByRole("tablist")).toBeNull();
    await user.click(within(palette()).getByRole("button", { name: "Filters" }));
    const tabs = within(palette()).getByRole("tablist", { name: "Search scope" });
    await user.click(within(tabs).getByRole("tab", { name: "Code" }));

    expect(
      await within(results()).findByRole("option", { name: /Fix waveform bars/ }),
    ).toHaveTextContent("atlas · feat/wave");
    expect(within(results()).getByRole("option", { name: /web/ })).toHaveTextContent("web · main");
    expect(within(results()).getByRole("option", { name: /atlas-docs/ })).toHaveTextContent(
      "New code thread · main",
    );

    await user.click(within(tabs).getByRole("tab", { name: "Chats" }));
    expect(within(results()).getByRole("option", { name: /Acme/ })).toBeInTheDocument();
    expect(within(results()).queryByRole("option", { name: /Fix waveform bars/ })).toBeNull();

    await user.click(within(tabs).getByRole("tab", { name: "All" }));
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "feat/wave");
    expect(
      within(results()).getByRole("option", { name: /Fix waveform bars/ }),
    ).toBeInTheDocument();
  });

  it("offers New teammate and Switch to Code actions", async () => {
    const { user } = await openSessionPage(new FakeEngine());
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "New teammate");
    await user.click(within(results()).getByRole("option", { name: /^New teammate/ }));
    expect(await screen.findByRole("dialog", { name: "New teammate" })).toBeInTheDocument();
    await user.keyboard("{Escape}");

    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "Switch to Code");
    await user.click(within(results()).getByRole("option", { name: /^Switch to Code/ }));
    expect(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Code",
      }),
    ).toHaveAttribute("aria-pressed", "true");
  });
});
