// The rail's chats, as the engine marks them.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { TaskView } from "../../src/contract/generated";
import { MARKS_EVERY_MS } from "../../src/renderer/api/chat-extras";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { openFromRail } from "./open-session";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });

describe("the rail's chats", () => {
  it("in the rail a chat waiting on the user is bold, one Atlas works in is not, and neither says a word", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    engine.seed("initech", [["rep", "And Initech?"]], "Initech");
    const task = (session: string, status: TaskView["status"], wait: string | null) =>
      engine.tasks.set(`task-${session}`, {
        steps: [],
        id: `task-${session}`,
        session_id: session,
        instruction: "Research",
        parent_id: null,
        status,
        wait_reason: wait,
        result: "",
        stop_requested: false,
        iterations: 1,
        spent_usd: 0,
        reserved_usd: 0,
        created_at: 1,
        updated_at: 2,
      });
    task("acme", "running", null);
    task("globex", "waiting", "answer");
    task("initech", "completed", null);
    await openMainWindow({ engine });
    await within(rail()).findByRole("button", { name: "Acme" });
    cleanup();
    engine.storeStep("acme");
    engine.storeStep("globex");
    engine.runElsewhere("initech", "And now?").complete("Initech signed.");
    await openMainWindow({ engine });

    const acme = await within(rail()).findByRole("button", { name: "Acme" });
    await waitFor(() =>
      expect(
        within(rail()).getByRole("button", { name: "Globex, waits on you" }),
      ).toHaveAccessibleDescription("Something new"),
    );
    expect(acme).not.toHaveAccessibleDescription();
    expect(within(rail()).getByRole("button", { name: "Initech" })).toHaveAccessibleDescription(
      "Something new",
    );
    for (const name of ["Acme", "Globex", "Initech"])
      expect(
        within(rail()).getByRole("button", { name: new RegExp(`^${name}`) }),
      ).toHaveTextContent(new RegExp(`^${name}$`));
  });

  it("draws the pause bars only on a chat stopped on the user, never on one that is only new", async () => {
    const engine = new FakeEngine();
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    engine.seed("initech", [["rep", "And Initech?"]], "Initech");
    engine.tasks.set("task-globex", {
      steps: [],
      id: "task-globex",
      session_id: "globex",
      instruction: "Research",
      parent_id: null,
      status: "waiting",
      wait_reason: "answer",
      result: "",
      stop_requested: false,
      iterations: 1,
      spent_usd: 0,
      reserved_usd: 0,
      created_at: 1,
      updated_at: 2,
    });
    await openMainWindow({ engine });
    await within(rail()).findByRole("button", { name: /^Initech/ });
    cleanup();
    engine.storeStep("globex");
    engine.runElsewhere("initech", "And now?").complete("Initech signed.");
    await openMainWindow({ engine });

    const globex = await waitFor(() =>
      within(rail()).getByRole("button", { name: "Globex, waits on you" }),
    );
    const initech = within(rail()).getByRole("button", { name: "Initech" });
    expect(initech).toHaveAccessibleDescription("Something new");
    const bars = (row: HTMLElement) => row.querySelector("[data-icon='pause']");
    expect(bars(globex)).not.toBeNull();
    expect(bars(initech)).toBeNull();
    for (const row of [globex, initech])
      expect(row.querySelector("span[title]")).toHaveClass("font-bold");
  });

  it("a chat waiting on the user's answer adds nothing to Needs you", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Connect Google"]], "Connect Google");
    engine.tasks.set("task-acme", {
      steps: [],
      id: "task-acme",
      session_id: "acme",
      instruction: "Connect Google",
      parent_id: null,
      status: "waiting",
      wait_reason: "answer",
      result: "",
      stop_requested: false,
      iterations: 1,
      spent_usd: 0,
      reserved_usd: 0,
      created_at: 1,
      updated_at: 2,
    });
    await openMainWindow({ engine });

    await waitFor(() =>
      expect(engine.requests.some((request) => request.method === "session.marks")).toBe(true),
    );
    await new Promise((resolve) => setTimeout(resolve, 500));

    expect(within(rail()).getByRole("button", { name: /^Needs you$/ })).toBeInTheDocument();
  });

  it("in the rail a chat turns bold as soon as Atlas finishes there, while the user is in another", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    const working: TaskView = {
      steps: [],
      id: "task-globex",
      session_id: "globex",
      instruction: "Research",
      parent_id: null,
      status: "running",
      wait_reason: null,
      result: "",
      stop_requested: false,
      iterations: 1,
      spent_usd: 0,
      reserved_usd: 0,
      created_at: 1,
      updated_at: 2,
    };
    engine.tasks.set(working.id, working);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await openMainWindow({ engine });
    await openFromRail("Acme");

    engine.runElsewhere("globex", "And now?").complete("Globex signed.");
    engine.tasks.set(working.id, { ...working, status: "completed" });
    await act(() => vi.advanceTimersByTimeAsync(MARKS_EVERY_MS));

    await waitFor(() =>
      expect(within(rail()).getByRole("button", { name: "Globex" })).toHaveAccessibleDescription(
        "Something new",
      ),
    );
  });

  it("in the rail a chat turns bold when Atlas sends a message there, though it is still working", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.seed("globex", [["rep", "Find me three gyms"]], "Gyms");
    engine.tasks.set("task-globex", {
      steps: [],
      id: "task-globex",
      session_id: "globex",
      instruction: "Research",
      parent_id: null,
      status: "running",
      wait_reason: null,
      result: "",
      stop_requested: false,
      iterations: 1,
      spent_usd: 0,
      reserved_usd: 0,
      created_at: 1,
      updated_at: 2,
    });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await openMainWindow({ engine });
    await openFromRail("Acme");

    engine.runElsewhere("globex", "And the dashboard?").send("On it: checking ratings now.");
    await act(() => vi.advanceTimersByTimeAsync(MARKS_EVERY_MS));

    await waitFor(() =>
      expect(within(rail()).getByRole("button", { name: "Gyms" })).toHaveAccessibleDescription(
        "Something new",
      ),
    );
  });
});
