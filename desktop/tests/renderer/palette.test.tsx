// ⌘K (old Atlas's Palette).
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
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
    expect(screen.getByRole("button", { name: "Rolodex" })).toBeInTheDocument();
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

  it("renders text-only options without row icons and clears the query with the clear button", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openSessionPage(engine);
    await user.keyboard("{Meta>}k{/Meta}");

    const input = within(palette()).getByRole("combobox", { name: "Search" });
    await user.type(input, "acme");
    const options = within(results()).getAllByRole("option");
    expect(options.length).toBeGreaterThan(0);
    for (const option of options) expect(option.querySelector("svg")).toBeNull();

    await user.click(within(palette()).getByRole("button", { name: "Clear search" }));
    expect(input).toHaveValue("");
  });
});
