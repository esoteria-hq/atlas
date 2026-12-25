// Tool steps in a chat: never shown, live or when a session is reopened
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CodeReadGroup, READ_TOOLS } from "../../src/renderer/app/session/CodeStepCards";
import type { ToolStep } from "../../src/renderer/store/chat";
import { FakeEngine } from "./fake-engine";
import { sessionLog, engineDoes, openSessionPage, openTeammateSession } from "./open-session";

const REMEMBERING_NORDICS = {
  doing: "Remembering “Covers the Nordics.” about you",
  did: "Remembered “Covers the Nordics.” about you",
};

const atlasMessages = () =>
  Array.from(sessionLog().querySelectorAll<HTMLElement>('[data-message="atlas"]')).map(
    (bubble) => bubble.textContent,
  );

describe("tool steps", () => {
  it("a session reopened from the rail shows each message in order and none of the steps", async () => {
    const engine = new FakeEngine();
    engine.seed("nordics", [
      ["rep", "Remember that I cover the Nordics"],
      [
        "atlas",
        "Got it: you cover the Nordics.",
        [
          {
            kind: "message",
            tool_call_id: "send-1",
            type: "text",
            content: "Saving that.",
            images: [],
            attachment: null,
            voice_memo: false,
          },
          {
            kind: "tool",
            tool_call_id: "call-1",
            name: "memory",
            arguments: { action: "add", target: "user", content: "Covers the Nordics." },
            ...REMEMBERING_NORDICS,
            ok: true,
            summary: "Entry added.",
            at: 1_791_558_000,
          },
          {
            kind: "message",
            tool_call_id: "send-2",
            type: "text",
            content: "Got it: you cover the Nordics.",
            images: [],
            attachment: null,
            voice_memo: false,
          },
        ],
      ],
    ]);
    const { user } = await openSessionPage(engine);
    await user.click(
      await screen.findByRole("button", { name: "Remember that I cover the Nordics" }),
    );

    await waitFor(() =>
      expect(atlasMessages()).toEqual(["Saving that.", "Got it: you cover the Nordics."]),
    );
    const log = within(sessionLog());
    expect(log.queryByRole("group", { name: "Atlas's steps" })).not.toBeInTheDocument();
    expect(log.queryByText("Entry added.")).not.toBeInTheDocument();
    expect(log.queryByText(REMEMBERING_NORDICS.did)).not.toBeInTheDocument();
  });

  it("a step that failed shows nothing; what Atlas says of it is its message", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Forget my quota{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.toolStart(
        "call-1",
        "memory",
        { action: "remove", target: "user", old_text: "quota" },
        { doing: "Forgetting something about you", did: "Forgot something about you" },
      ),
    );
    await engineDoes(() => run.toolComplete("call-1", "memory", false, "No entry matched."));
    await engineDoes(() => run.send("I had nothing saved about your quota."));
    await engineDoes(() => run.complete());

    const log = within(sessionLog());
    expect(log.queryByText(/Failed:/)).not.toBeInTheDocument();
    expect(log.queryByText(/No entry matched/)).not.toBeInTheDocument();
    expect(atlasMessages()).toEqual(["I had nothing saved about your quota."]);
  });

  it("groups CodeSymbols steps inside CodeReadGroup with target chips and match counts", () => {
    expect(READ_TOOLS.has("CodeSymbols")).toBe(true);
    const steps: ToolStep[] = [
      {
        kind: "tool",
        callId: "sym-1",
        name: "CodeSymbols",
        arguments: { action: "outline", path: "atlas/tools/code_symbols.py" },
        doing: "Reading outline of atlas/tools/code_symbols.py",
        did: "Read outline of atlas/tools/code_symbols.py",
        state: "done",
        summary: "",
        waiting: null,
        at: null,
        infoCards: [],
        detail: { kind: "search", match_count: 12 },
      },
      {
        kind: "tool",
        callId: "sym-2",
        name: "CodeSymbols",
        arguments: { action: "find", query: "SymbolInfo", path: "atlas/tools" },
        doing: "Finding symbol SymbolInfo",
        did: "Found symbol SymbolInfo",
        state: "done",
        summary: "",
        waiting: null,
        at: null,
        infoCards: [],
        detail: { kind: "search", match_count: 1 },
      },
    ];

    const { container } = render(<CodeReadGroup steps={steps} />);
    const group = container.querySelector<HTMLDetailsElement>("[data-code-reads]");
    expect(group).not.toBeNull();
    expect(group?.querySelector("summary")).toHaveTextContent("Searched workspace (2 steps)");
    expect(within(group as HTMLElement).getByText("code_symbols.py")).toBeInTheDocument();
    expect(within(group as HTMLElement).getAllByText("SymbolInfo")).toHaveLength(2);
    expect(within(group as HTMLElement).getByText("12 matches")).toBeInTheDocument();
    expect(within(group as HTMLElement).getByText("1 match")).toBeInTheDocument();
    expect(within(group as HTMLElement).getByText("in atlas/tools")).toBeInTheDocument();
  });
});
