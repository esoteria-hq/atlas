// Command approval cards show hidden, control, bidi, and filler Unicode characters as explicit
// U+XXXX pills inside an LTR-isolated monospace block so nothing can visually spoof a command.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { segmentCommand } from "../../src/shared/command-segments";
import { FakeEngine } from "./fake-engine";
import { cardOf, openMainWindow, railTo } from "./open-main-window";

const COMMAND_CARD: ApprovalCard = {
  id: "cmd-1",
  session_id: "session-1",
  kind: "tool.action",
  account: "rowan@example.com",
  summary: "Run a command on your Mac",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "tool.action",
    tool_action: {
      app: "Mac",
      lines: [
        { label: "Command", value: "echo hi" },
        { label: "Folder", value: "~" },
      ],
    },
  },
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Run",
  place: "approvals",
  category: "answer",
};

async function openCommandCard(command: string) {
  const engine = new FakeEngine();
  engine.cards.set(COMMAND_CARD.id, {
    ...structuredClone(COMMAND_CARD),
    body: {
      kind: "tool.action",
      tool_action: {
        app: "Mac",
        lines: [
          { label: "Command", value: command },
          { label: "Folder", value: "~" },
        ],
      },
    },
  });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  return screen.getByRole("region", { name: cardOf(COMMAND_CARD.summary) });
}

describe("segmentCommand", () => {
  it("keeps plain ASCII spaces and text together, and splits line breaks and tabs", () => {
    expect(segmentCommand("ls -la\tfoo\r\nbar\nbaz\rqux")).toEqual([
      { kind: "text", value: "ls -la" },
      { kind: "tab" },
      { kind: "text", value: "foo" },
      { kind: "line-break", raw: "\r\n" },
      { kind: "text", value: "bar" },
      { kind: "line-break", raw: "\n" },
      { kind: "text", value: "baz" },
      { kind: "line-break", raw: "\r" },
      { kind: "text", value: "qux" },
    ]);
  });

  it("escapes control, format, bidi, non-ASCII spaces, private-use, surrogates, and invisible fillers", () => {
    const samples: [string, string][] = [
      ["\u0000", "U+0000"],
      ["\u001b", "U+001B"],
      ["\u00a0", "U+00A0"],
      ["\u034f", "U+034F"],
      ["\u115f", "U+115F"],
      ["\u1160", "U+1160"],
      ["\u17b4", "U+17B4"],
      ["\u180e", "U+180E"],
      ["\u200b", "U+200B"],
      ["\u2028", "U+2028"],
      ["\u2029", "U+2029"],
      ["\u202e", "U+202E"],
      ["\u2066", "U+2066"],
      ["\u2800", "U+2800"],
      ["\u3164", "U+3164"],
      ["\ue000", "U+E000"],
      ["\ufe0f", "U+FE0F"],
      ["\ufeff", "U+FEFF"],
      ["\uffa0", "U+FFA0"],
      ["\ud800", "U+D800"],
      [String.fromCodePoint(0xe0041), "U+E0041"],
      [String.fromCodePoint(0xe0100), "U+E0100"],
    ];
    for (const [char, expected] of samples) {
      expect(segmentCommand(`a${char}b`)).toEqual([
        { kind: "text", value: "a" },
        { kind: "escape", label: expected, raw: char },
        { kind: "text", value: "b" },
      ]);
    }
  });
});

describe("local command approval card", () => {
  it("renders hidden, bidi, tab, and line-break pills inside an LTR-isolated monospace pre", async () => {
    const command = `\tcurl\u00a0example.com\u200b\u202e#safe\nrm -rf /tmp/x${String.fromCodePoint(0xe0100)}`;
    const card = await openCommandCard(command);
    const pre = within(card).getByLabelText("Command");

    expect(pre.tagName).toBe("PRE");
    expect(pre).toHaveAttribute("dir", "ltr");
    expect(pre.textContent).toContain("⇥");
    expect(pre.textContent).toContain("↵");
    expect(pre.textContent).toContain("\n");
    expect(pre.textContent).not.toContain("\u202e");
    expect(pre.textContent).not.toContain("\u200b");

    const escapes = [...pre.querySelectorAll('[data-local-tool-escape="true"]')].map(
      (node) => node.textContent,
    );
    expect(escapes).toEqual(["U+00A0", "U+200B", "U+202E", "U+E0100"]);
  });
});
