// 1-click Claude Code & Codex importer in the Code rail: opening the dialog, displaying grouped
// MCP servers / skills / chats with source and imported badges, toggling checkboxes, and applying.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { CodeImportApplyParams, CodeImportScanResult } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openSessionPage } from "./open-session";

type DynamicHandler = (
  params: Record<string, unknown>,
  exchange: { answer: (result: unknown) => void },
) => void;

function setDynamicHandler(engine: FakeEngine, method: string, handler: DynamicHandler): void {
  const table = engine.handlers as unknown as Record<string, DynamicHandler>;
  table[method] = handler;
}

const SAMPLE_SCAN: CodeImportScanResult = {
  mcp_servers: [
    {
      id: "claude:mcp:github",
      source: "claude",
      name: "github",
      transport: "stdio",
      target: "npx @modelcontextprotocol/server-github",
      env_keys: ["GITHUB_TOKEN"],
      origin: "~/.claude/settings.json",
      already_imported: false,
    },
    {
      id: "codex:mcp:sentry",
      source: "codex",
      name: "sentry",
      transport: "http",
      target: "https://mcp.sentry.dev/mcp",
      env_keys: [],
      origin: "~/.codex/config.toml",
      already_imported: true,
    },
  ],
  skills: [
    {
      id: "codex:skill:sql-audit",
      source: "codex",
      name: "sql-audit",
      description: "Audit SQL queries for index usage.",
      origin: "~/.codex/skills",
      already_imported: false,
    },
  ],
  chats: [
    {
      id: "import:claude:sess-1",
      source: "claude",
      title: "Fix flaky websocket reconnect",
      workspace_root: "/Users/dev/src/atlas",
      message_count: 4,
      total_message_count: 4,
      trimmed: false,
      updated_at: 1_766_200_000,
      already_imported: false,
    },
    {
      id: "import:antigravity:conv-99",
      source: "antigravity",
      title: "Refactor diff viewer",
      workspace_root: "/Users/dev/src/atlas",
      message_count: 500,
      total_message_count: 640,
      trimmed: true,
      updated_at: 1_766_205_000,
      already_imported: false,
    },
  ],
};

describe("CodeImportDialog from the Code rail", () => {
  afterEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it("opens from the Code rail, displays discovered items, toggles checkboxes, and submits code_import.apply", async () => {
    const engine = new FakeEngine();
    const appliedCalls: CodeImportApplyParams[] = [];

    setDynamicHandler(engine, "code_import.scan", (_params, { answer }) => {
      answer(SAMPLE_SCAN);
    });
    setDynamicHandler(engine, "code_import.apply", (params, { answer }) => {
      appliedCalls.push(params as unknown as CodeImportApplyParams);
      answer({
        imported: { mcp_servers: 1, skills: 0, chats: 1 },
        skipped: { mcp_servers: 0, skills: 0, chats: 0 },
        errors: [],
        imported_session_ids: ["imported-s-1"],
      });
    });

    const { user } = await openSessionPage(engine);
    const nav = screen.getByRole("navigation", { name: "Atlas" });
    await user.click(within(nav).getByRole("button", { name: "Code" }));

    const codeSection = screen.getByRole("region", { name: "Code" });
    await user.click(
      within(codeSection).getByRole("button", {
        name: "Import from Claude Code, Codex, or Antigravity",
      }),
    );

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText("Import from Claude Code, Codex, and Antigravity"),
    ).toBeInTheDocument();

    const githubBox = await within(dialog).findByRole("checkbox", { name: "github" });
    const sentryBox = within(dialog).getByRole("checkbox", { name: "sentry" });
    const skillBox = within(dialog).getByRole("checkbox", { name: "sql-audit" });
    const chatBox = within(dialog).getByRole("checkbox", {
      name: "Fix flaky websocket reconnect",
    });
    const agyChatBox = within(dialog).getByRole("checkbox", {
      name: "Refactor diff viewer",
    });
    const preserveBox = within(dialog).getByRole("checkbox", {
      name: "Continue in original harness",
    });

    expect(githubBox).toBeChecked();
    expect(sentryBox).not.toBeChecked();
    expect(sentryBox).toBeDisabled();
    expect(skillBox).toBeChecked();
    expect(chatBox).toBeChecked();
    expect(agyChatBox).toBeChecked();
    expect(preserveBox).toBeChecked();
    expect(within(dialog).getByText("Imported")).toBeInTheDocument();
    expect(within(dialog).getAllByText("Claude Code").length).toBeGreaterThan(0);
    expect(within(dialog).getAllByText("Codex").length).toBeGreaterThan(0);
    expect(within(dialog).getAllByText("Antigravity").length).toBeGreaterThan(0);
    expect(within(dialog).getByText(/Latest 500 of 640 messages/)).toBeInTheDocument();
    expect(within(dialog).getByText("4 selected")).toBeInTheDocument();

    await user.click(skillBox);
    expect(skillBox).not.toBeChecked();
    expect(within(dialog).getByText("3 selected")).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Import selected" }));

    await waitFor(() => expect(appliedCalls).toHaveLength(1));
    expect(appliedCalls[0]).toMatchObject({
      source: "all",
      mcp_ids: ["claude:mcp:github"],
      skill_ids: [],
      chat_ids: ["import:claude:sess-1", "import:antigravity:conv-99"],
      preserve_harness: true,
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("shows an empty state when nothing is discovered", async () => {
    const engine = new FakeEngine();
    setDynamicHandler(engine, "code_import.scan", (_params, { answer }) => {
      answer({ mcp_servers: [], skills: [], chats: [] });
    });

    const { user } = await openSessionPage(engine);
    const nav = screen.getByRole("navigation", { name: "Atlas" });
    await user.click(within(nav).getByRole("button", { name: "Code" }));

    const codeSection = screen.getByRole("region", { name: "Code" });
    await user.click(
      within(codeSection).getByRole("button", {
        name: "Import from Claude Code, Codex, or Antigravity",
      }),
    );

    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("Nothing found to import")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Import selected" })).toBeDisabled();
  });
});
