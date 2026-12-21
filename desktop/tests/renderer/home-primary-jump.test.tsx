// Home cards delivered to Primary jump straight to Primary's message and highlight it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { within } from "@testing-library/react";
import { eventually } from "./eventually";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { minutesAgo, output } from "./home-today-world";

describe("Home to Primary message jump", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 4, 12));
  });
  afterEach(() => vi.useRealTimers());

  it("renders a Primary summary row on Home and jumps straight to that Primary message on click", async () => {
    const engine = new FakeEngine();
    const primarySession = engine.stored.session("session-atlas");
    primarySession.title = "Primary";
    primarySession.teammateId = "tm_atlas";
    primarySession.messages.push(
      {
        id: 101,
        role: "rep",
        text: "Earlier chat message",
        created_at: minutesAgo(30),
        parts: [],
        interrupted: false,
        compacted: false,
      },
      {
        id: 205,
        role: "atlas",
        text: "Tiger Data emailed that encrypted PopSQL credentials were copied. Rotate them today.",
        created_at: minutesAgo(3),
        parts: [
          {
            kind: "message",
            tool_call_id: "call-popsql",
            type: "text",
            content:
              "Tiger Data emailed that encrypted PopSQL credentials were copied. Rotate them today.",
            images: [],
            attachment: null,
            voice_memo: false,
          },
        ],
        interrupted: false,
        compacted: false,
      },
    );

    atlasWork(engine, "wake-popsql", {
      title: "PopSQL recommends rotating saved credentials today",
      communication:
        "Tiger Data says an attacker copied encrypted PopSQL credentials; rotate them today.",
      scheduled_at: minutesAgo(3),
      primary_delivery: {
        teammate_id: "tm_atlas",
        session_id: "session-atlas",
        message_id: 205,
      },
    });

    const scrollSpy = vi.fn();
    Element.prototype.scrollIntoView = scrollSpy;

    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    const row = await within(region).findByRole("button", {
      name: /^PopSQL recommends rotating saved credentials today/,
    });
    expect(row).toHaveTextContent("Primary");
    expect(row).toHaveTextContent(
      "Tiger Data says an attacker copied encrypted PopSQL credentials; rotate them today.",
    );

    await user.click(row);

    await eventually(() => {
      const target = document.querySelector('article[data-message="s205"]');
      expect(target).not.toBeNull();
      expect(target).toHaveTextContent("Tiger Data emailed that encrypted PopSQL credentials");
      expect(scrollSpy).toHaveBeenCalled();
    });
  });

  it("jumps from a Primary-delivered Morning brief on Home straight to Primary's message", async () => {
    const engine = new FakeEngine();
    const primarySession = engine.stored.session("session-atlas");
    primarySession.title = "Primary";
    primarySession.teammateId = "tm_atlas";
    primarySession.messages.push({
      id: 310,
      role: "atlas",
      text: "Morning brief: PopSQL credentials need rotation before 8:30 PM.",
      created_at: minutesAgo(10),
      parts: [
        {
          kind: "message",
          tool_call_id: "call-brief",
          type: "text",
          content: "Morning brief: PopSQL credentials need rotation before 8:30 PM.",
          images: [],
          attachment: null,
          voice_memo: false,
        },
      ],
      interrupted: false,
      compacted: false,
    });

    engine.documents.set("brief-1", {
      id: "brief-1",
      kind: "morning",
      title: "Morning brief: PopSQL credentials need rotation",
      for_date: "2026-11-04",
      created_at: minutesAgo(10),
      task_id: "task-brief-1",
      preview: "Rotate saved PopSQL credentials today.",
      body: "Top priority: rotate PopSQL saved credentials today.",
      read_at: null,
      sources: [],
      more_sources: 0,
      primary_delivery: {
        teammate_id: "tm_atlas",
        session_id: "session-atlas",
        message_id: 310,
      },
    });

    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    const row = await within(region).findByRole("button", {
      name: /^Morning brief: PopSQL credentials need rotation/,
    });
    await user.click(row);

    await eventually(() => {
      const target = document.querySelector('article[data-message="s310"]');
      expect(target).not.toBeNull();
      expect(target).toHaveTextContent(
        "Morning brief: PopSQL credentials need rotation before 8:30 PM.",
      );
    });
  });
});
