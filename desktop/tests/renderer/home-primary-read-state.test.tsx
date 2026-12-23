// Reading Primary clears its rail dot, marks Primary-delivered Home rows read, and does not
// bounce the dot back when session.list lags behind a stored message already seen in chat.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { minutesAgo, output } from "./home-today-world";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });

describe("Primary delivery and teammate read-state unification", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 4, 12));
  });

  afterEach(() => {
    vi.useRealTimers();
    localStorage.clear();
    sessionStorage.clear();
  });

  it("marks Primary-delivered Home findings and Morning brief read after opening Primary from the rail", async () => {
    const engine = new FakeEngine();
    const primarySession = engine.stored.session("session-atlas");
    primarySession.title = "Atlas";
    primarySession.teammateId = "tm_atlas";
    const earlier = minutesAgo(60);
    const briefAt = minutesAgo(10);
    const wakeAt = minutesAgo(5);
    primarySession.messages.push(
      {
        id: 100,
        role: "rep",
        text: "Earlier check-in",
        created_at: earlier,
        parts: [],
        interrupted: false,
        compacted: false,
      },
      {
        id: 200,
        role: "atlas",
        text: "Morning brief: confirm PopSQL credential rotation.",
        created_at: briefAt + 5,
        parts: [
          {
            kind: "message",
            tool_call_id: "call-brief",
            type: "text",
            content: "Morning brief: confirm PopSQL credential rotation.",
            images: [],
            attachment: null,
            voice_memo: false,
          },
        ],
        interrupted: false,
        compacted: false,
      },
      {
        id: 205,
        role: "atlas",
        text: "GDPx offers a reference for your finance evals.",
        created_at: wakeAt + 5,
        parts: [
          {
            kind: "message",
            tool_call_id: "call-wake",
            type: "text",
            content: "GDPx offers a reference for your finance evals.",
            images: [],
            attachment: null,
            voice_memo: false,
          },
        ],
        interrupted: false,
        compacted: false,
      },
    );
    primarySession.lastActivityAt = wakeAt + 5;

    // Seed prior read cursor at `earlier` so Primary starts with an unread dot.
    localStorage.setItem(
      "atlas.sessions.seen",
      JSON.stringify({ since: earlier, at: { "session-atlas": earlier } }),
    );

    engine.documents.set("brief-1", {
      id: "brief-1",
      kind: "morning",
      title: "Confirm PopSQL credential rotation",
      for_date: "2026-11-04",
      created_at: briefAt,
      task_id: "task-brief-1",
      preview: "Rotate saved PopSQL credentials today.",
      body: "Rotate saved PopSQL credentials today.",
      read_at: null,
      sources: [],
      more_sources: 0,
      primary_delivery: {
        teammate_id: "tm_atlas",
        session_id: "session-atlas",
        message_id: 200,
        delivered_at: briefAt,
      },
    });

    atlasWork(engine, "wake-gdpx", {
      title: "GDPx offers a reference for your finance evals",
      communication: "SemiAnalysis quant benchmark scores models against market data.",
      scheduled_at: wakeAt - 10,
      primary_delivery: {
        teammate_id: "tm_atlas",
        session_id: "session-atlas",
        message_id: 205,
        delivered_at: wakeAt,
      },
    });

    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const team = await within(rail()).findByRole("list", { name: "Team" });
    await waitFor(() =>
      expect(within(team).getByRole("button", { name: "Atlas, unread" })).toBeVisible(),
    );

    const beforeRegion = await output();
    expect(
      within(beforeRegion).getByRole("button", {
        name: "Confirm PopSQL credential rotation, unread",
      }),
    ).toBeVisible();
    expect(
      within(beforeRegion).getByRole("button", {
        name: "GDPx offers a reference for your finance evals, new",
      }),
    ).toBeVisible();

    await user.click(within(team).getByRole("button", { name: "Atlas, unread" }));
    await screen.findByText("GDPx offers a reference for your finance evals.");

    await user.click(within(rail()).getByRole("button", { name: "Home" }));
    const afterRegion = await output();
    await waitFor(() => {
      expect(
        within(afterRegion).queryByRole("button", {
          name: "GDPx offers a reference for your finance evals, new",
        }),
      ).toBeNull();
      expect(
        within(afterRegion).getByRole("button", {
          name: "GDPx offers a reference for your finance evals",
        }),
      ).toBeVisible();
      expect(
        within(afterRegion).queryByRole("button", {
          name: "Confirm PopSQL credential rotation, unread",
        }),
      ).toBeNull();
      expect(
        within(afterRegion).getByRole("button", {
          name: "Confirm PopSQL credential rotation",
        }),
      ).toBeVisible();
    });
    expect(within(team).queryByRole("button", { name: "Atlas, unread" })).toBeNull();
  });

  it("does not bounce the unread dot back when session.list lags behind a stored message seen in Primary", async () => {
    const engine = new FakeEngine();
    const primarySession = engine.stored.session("session-atlas");
    primarySession.title = "Atlas";
    primarySession.teammateId = "tm_atlas";
    const t1 = minutesAgo(30);
    const t2 = minutesAgo(2);
    primarySession.messages.push(
      {
        id: 100,
        role: "rep",
        text: "Earlier check-in",
        created_at: t1,
        parts: [],
        interrupted: false,
        compacted: false,
      },
      {
        id: 210,
        role: "atlas",
        text: "Fresh proactive update already in history.",
        created_at: t2,
        parts: [
          {
            kind: "message",
            tool_call_id: "call-fresh",
            type: "text",
            content: "Fresh proactive update already in history.",
            images: [],
            attachment: null,
            voice_memo: false,
          },
        ],
        interrupted: false,
        compacted: false,
      },
    );
    // Simulate stale session.list still reporting t1 while session.history already has t2.
    primarySession.lastActivityAt = t1;
    const origSessionList = engine.handlers["session.list"];
    let staleList = true;
    engine.handlers["session.list"] = (params, exchange) => {
      if (!staleList) return origSessionList(params, exchange);
      exchange.answer({
        sessions: [
          {
            id: "session-atlas",
            title: "Atlas",
            preview: "Earlier check-in",
            last_activity_at: t1,
            last_reply_at: t1,
            chat_mode: "teammate",
            teammate_id: "tm_atlas",
          },
        ],
      });
    };

    localStorage.setItem(
      "atlas.sessions.seen",
      JSON.stringify({ since: t1, at: { "session-atlas": t1 } }),
    );

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Atlas" }));
    await screen.findByText("Fresh proactive update already in history.");

    await user.click(within(rail()).getByRole("button", { name: "Home" }));
    staleList = false;
    primarySession.lastActivityAt = t2;
    await act(async () => {
      engine.pages.changed(["chats"]);
    });

    await waitFor(() => {
      expect(within(team).queryByRole("button", { name: "Atlas, unread" })).toBeNull();
    });
  });
});
