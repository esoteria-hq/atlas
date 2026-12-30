// Code's first page: its repository first, its own starts, and a first message that begins a coding
// thread there.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { $codeTab } from "../../src/renderer/store/code-tab";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

type Handler = (params: unknown, exchange: { answer: (result: unknown) => void }) => void;
const handle = (engine: FakeEngine, method: string, handler: Handler) => {
  (engine.handlers as unknown as Record<string, Handler>)[method] = handler;
};

afterEach(() => $codeTab.set(false));

const SHOP = { name: "shop", path: "/src/shop", branch: "fix/cart-total", repo: "acme/shop" };

async function openCode({ used = false, sessions = [] as unknown[], pr = null as unknown } = {}) {
  const engine = new FakeEngine();
  const created: unknown[] = [];
  engine.seed("code-1", [], "");
  handle(engine, "code_git.repos", (_, { answer }) =>
    answer({ repos: [{ ...SHOP, last_used_at: used ? 1_766_200_000 : null }] }),
  );
  handle(engine, "code_session.list", (_, { answer }) => answer({ sessions }));
  handle(engine, "code_pr.status", (_, { answer }) =>
    answer(
      pr ?? {
        status: "unavailable",
        branch: "",
        default_base_branch: "main",
        repo: "",
        checks: [],
        threads: [],
      },
    ),
  );
  handle(engine, "code_session.create", (params, { answer }) => {
    created.push(params);
    answer({
      session: {
        session_id: "code-1",
        workspace_root: SHOP.path,
        branch: SHOP.branch,
        repo: SHOP.repo,
        approval_mode: "ask",
      },
      epoch: "e1",
    });
  });
  const page = await openMainWindow({ engine });
  await page.user.click(screen.getByRole("button", { name: "Start a new chat" }));
  const rail = screen.getByRole("navigation", { name: "Atlas" });
  await page.user.click(within(rail).getByRole("button", { name: "Code" }));
  await screen.findByRole("heading", { name: "What are we building?" });
  return { ...page, engine, created };
}

describe("Code's first page", () => {
  it("asks for a repository first, and offers starts about code alone", async () => {
    await openCode();
    const main = within(screen.getByRole("main"));
    const choose = main.getByRole("button", { name: "Choose a repository" });
    const box = main.getByRole("textbox", { name: "Message Atlas" });
    expect(choose.compareDocumentPosition(box) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const starts = within(main.getByRole("list", { name: "Start with" })).getAllByRole("button");
    expect(starts.map((start) => start.textContent)).toEqual([
      "Find and fix a bug",
      "Review my recent changes",
      "Explain this codebase",
    ]);
    expect(main.queryByText("Prep for my next meeting")).toBeNull();
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(crumbs).toHaveTextContent(/^Code/);
  });

  it("with no repository, a message opens the picker, keeps its words and starts nothing", async () => {
    const { user, engine, created } = await openCode();
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    await user.type(box, "Fix the cart total{Enter}");
    expect(await screen.findByRole("dialog", { name: "Open a repository" })).toBeVisible();
    expect(created).toEqual([]);
    expect(engine.requests.filter((each) => each.method === "prompt.submit")).toEqual([]);
    await user.keyboard("{Escape}");
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue(
      "Fix the cart total",
    );
  });

  it("starts one coding thread in the repository last used, and sends the message into it", async () => {
    const { user, engine, created } = await openCode({ used: true });
    expect(await screen.findByRole("button", { name: "Repository: shop" })).toHaveTextContent(
      "fix/cart-total",
    );
    await user.type(
      screen.getByRole("textbox", { name: "Message Atlas" }),
      "Fix the cart total{Enter}",
    );
    await waitFor(() =>
      expect(
        engine.requests
          .filter((each) => each.method === "prompt.submit")
          .map((each) => each.params),
      ).toMatchObject([{ session_id: "code-1", text: "Fix the cart total" }]),
    );
    expect(created).toMatchObject([{ workspace_root: SHOP.path }]);
    expect(engine.requests.filter((each) => each.method === "session.create")).toEqual([]);
  });

  it("leads with the checks that fail on the branch, and lists the branches worked on", async () => {
    const { user } = await openCode({
      used: true,
      sessions: [
        {
          session_id: "code-1",
          title: "Cart total",
          workspace_root: SHOP.path,
          branch: SHOP.branch,
          repo: SHOP.repo,
          approval_mode: "ask",
          last_activity_at: 1_766_200_000,
        },
      ],
      pr: {
        status: "ok",
        branch: SHOP.branch,
        default_base_branch: "main",
        repo: SHOP.repo,
        checks: [
          { name: "unit", state: "fail", conclusion: "failure" },
          { name: "lint", state: "pass", conclusion: "success" },
        ],
        threads: [],
      },
    });
    const starts = await screen.findByRole("list", { name: "Start with" });
    const fix = await within(starts).findByRole("button", { name: /^Fix the failing check/ });
    expect(fix).toHaveTextContent("fix/cart-total · unit");
    expect(within(starts).getAllByRole("button")[0]).toBe(fix);
    const recent = screen.getByRole("list", { name: "Recent branches" });
    expect(within(recent).getByRole("button", { name: /Cart total/ })).toHaveTextContent(
      "shop · fix/cart-total",
    );
    await user.click(fix);
    await waitFor(() =>
      expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue(
        "These checks fail on fix/cart-total: unit. Find out why and fix them.",
      ),
    );
  });

  it("goes back to an ordinary chat on Chat instead", async () => {
    const { user } = await openCode();
    await user.click(screen.getByRole("button", { name: "Chat instead" }));
    expect(await screen.findByRole("heading", { name: "What should we work on?" })).toBeVisible();
  });
});
