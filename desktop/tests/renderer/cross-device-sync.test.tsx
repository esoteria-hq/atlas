// Cross-device sync, Dock badge counting, notification auto-dismiss, Library pins,
// and reconnect DM alerts.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApprovalCard, EventFrame } from "../../src/contract/generated";
import type { NotificationDismissFilter } from "../../src/preload/edges/alerts";
import type { SyncState } from "../../src/renderer/api/sync";
import {
  $pinnedLibrary,
  $syncState,
  connectSync,
  mergeSeen,
  syncMarkSessionRead,
} from "../../src/renderer/store/sync-state";
import { webAlerts } from "../../web/alerts";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { FakeSettings } from "./fake-settings";
import { openMake, publish, tiles } from "./make-world";
import { openMainWindow, railTo, settingsTo } from "./open-main-window";

type SyncHandler = (
  params: Record<string, unknown>,
  exchange: { answer: (result: unknown) => void },
) => void;

function attachSyncHandlers(
  engine: FakeEngine,
  initial: Partial<SyncState> = {},
): {
  state: SyncState;
  calls: { method: string; params: Record<string, unknown> }[];
  emitProfileEvent: (type: string, payload: Record<string, unknown>) => void;
} {
  const state: SyncState = {
    seen_baseline: null,
    seen_cursors: {},
    pinned_sessions: [],
    pinned_library: [],
    reconnect_alert_channel: "none",
    reconnect_alert_target: null,
    ...initial,
  };
  const calls: { method: string; params: Record<string, unknown> }[] = [];
  const handlers = engine.handlers as unknown as Record<string, SyncHandler>;

  handlers["sync.state"] = (params, { answer }) => {
    calls.push({ method: "sync.state", params });
    answer(structuredClone(state));
  };

  handlers["sync.mark_read"] = (params, { answer }) => {
    calls.push({ method: "sync.mark_read", params });
    const sessionId = String(params.session_id ?? "");
    const seenAt = Number(params.seen_at ?? 0);
    const baseline = params.baseline;
    if (typeof baseline === "number") {
      state.seen_baseline =
        state.seen_baseline === null ? baseline : Math.max(state.seen_baseline, baseline);
    }
    if (sessionId) {
      const prev = state.seen_cursors[sessionId];
      state.seen_cursors[sessionId] = prev === undefined ? seenAt : Math.max(prev, seenAt);
    }
    answer(structuredClone(state));
  };

  handlers["sync.set_pin"] = (params, { answer }) => {
    calls.push({ method: "sync.set_pin", params });
    const kind = params.kind;
    const itemId = String(params.item_id ?? "");
    const pinned = Boolean(params.pinned);
    if (kind === "session") {
      state.pinned_sessions = pinned
        ? [itemId, ...state.pinned_sessions.filter((id) => id !== itemId)]
        : state.pinned_sessions.filter((id) => id !== itemId);
    } else if (kind === "library") {
      state.pinned_library = pinned
        ? [itemId, ...state.pinned_library.filter((id) => id !== itemId)]
        : state.pinned_library.filter((id) => id !== itemId);
    }
    answer(structuredClone(state));
  };

  handlers["sync.set_reconnect_alerts"] = (params, { answer }) => {
    calls.push({ method: "sync.set_reconnect_alerts", params });
    const channel = params.channel;
    if (channel === "none" || channel === "slack" || channel === "teams") {
      state.reconnect_alert_channel = channel;
    }
    state.reconnect_alert_target = typeof params.target === "string" ? params.target : null;
    answer(structuredClone(state));
  };

  const emitProfileEvent = (type: string, payload: Record<string, unknown>) => {
    const frame = {
      jsonrpc: "2.0",
      method: "event",
      params: { type, payload },
    } as unknown as EventFrame;
    for (const socket of engine.sockets) socket.deliver(frame);
  };

  return { state, calls, emitProfileEvent };
}

const sessionsGroup = () => screen.getByRole("group", { name: "Chats" });

describe("cross-device sync", () => {
  it("clears unread state and updates pinned chats and Library items live on remote sync.changed", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme?"],
        ["atlas", "Acme is on track."],
      ],
      "Acme",
    );
    engine.seed(
      "globex",
      [
        ["rep", "How is Globex?"],
        ["atlas", "Globex is quiet."],
      ],
      "Globex",
    );
    const pub = publish(engine, { id: "lib-deck-1", name: "Board deck.pptx", kind: "office" });
    publish(engine, { id: "lib-pic-2", name: "Harbour.png", kind: "image" });
    const sync = attachSyncHandlers(engine);

    await openMainWindow({ engine });
    await within(sessionsGroup()).findByRole("button", { name: "Acme" });
    cleanup();

    engine.runElsewhere("acme", "Any updates?").complete("Signed the expansion.");
    const acmeEntry = engine.stored.listed().find((session) => session.id === "acme");
    expect(acmeEntry).toBeDefined();

    const { user } = await openMainWindow({ engine });
    const acmeButton = await within(sessionsGroup()).findByRole("button", {
      name: "Acme",
      description: "Something new",
    });
    expect(acmeButton).toBeVisible();

    act(() => {
      sync.emitProfileEvent("sync.changed", {
        source_device_id: "other-device",
        state: {
          seen_baseline: sync.state.seen_baseline,
          seen_cursors: { acme: (acmeEntry?.last_activity_at ?? 0) + 1 },
          pinned_sessions: ["acme"],
          pinned_library: [pub.id],
          reconnect_alert_channel: "slack",
          reconnect_alert_target: null,
        },
      });
    });

    await waitFor(() =>
      expect(
        within(sessionsGroup()).getByRole("button", { name: "Acme" }),
      ).not.toHaveAccessibleDescription(),
    );

    const orderedLabels = within(sessionsGroup())
      .getAllByRole("button")
      .map((button) => button.getAttribute("aria-label"));
    expect(orderedLabels[0]).toBe("Acme");

    await railTo(user, "Make");
    await screen.findByRole("heading", { level: 1, name: "Make" });
    const pinnedSection = await screen.findByRole("region", { name: "Pinned" });
    expect(within(pinnedSection).getByRole("button", { name: /^Board deck\.pptx,/ })).toBeVisible();
  });

  it("sets the Dock badge to waiting approvals plus unread conversations, never raw messages", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "First"],
        ["atlas", "Reply 1"],
      ],
      "Acme",
    );
    engine.seed(
      "globex",
      [
        ["rep", "Second"],
        ["atlas", "Reply 2"],
      ],
      "Globex",
    );
    attachSyncHandlers(engine);

    await openMainWindow({ engine });
    await within(sessionsGroup()).findByRole("button", { name: "Acme" });
    cleanup();

    // Multiple unread replies in one conversation still count as 1 unread conversation.
    engine.atlasSaid("acme", "Update 1");
    engine.atlasSaid("acme", "Update 2");
    engine.atlasSaid("acme", "Update 3");
    engine.atlasSaid("globex", "Globex replied");

    atlasWork(
      engine,
      "stalled-run",
      {
        title: "Inbox sweep stopped",
        needs_you: true,
        stuck: { fix: "try_again", reason: "Stopped making progress." },
      },
      { status: "waiting", wait_reason: "stalled" },
    );

    const badgeCalls: number[] = [];
    const { user } = await openMainWindow({
      engine,
      bridge: {
        dock: { setBadge: (count) => badgeCalls.push(count) },
      },
    });

    // 1 stopping approval + 2 unread conversations = 3 (not 1 + 4 messages = 5).
    await waitFor(() => expect(badgeCalls.at(-1)).toBe(3));

    await user.click(within(sessionsGroup()).getByRole("button", { name: "Acme" }));
    await waitFor(() => expect(badgeCalls.at(-1)).toBe(2));
  });

  it("dismisses OS alerts on notification.dismissed profile events and settled approval.update events", async () => {
    const engine = new FakeEngine();
    const sync = attachSyncHandlers(engine);
    const dismissed: NotificationDismissFilter[] = [];

    await openMainWindow({
      engine,
      bridge: {
        alerts: {
          deviceId: async () => "test-device",
          show: async () => true,
          dismiss: (filter) => dismissed.push(filter),
          onOpen: () => () => undefined,
        },
      },
    });

    act(() => {
      sync.emitProfileEvent("notification.dismissed", {
        notification_ids: ["n-1"],
        session_ids: ["s-1"],
        card_ids: ["c-1"],
        execution_ids: ["e-1"],
        reason: "session_read",
      });
    });

    await waitFor(() =>
      expect(dismissed).toContainEqual({
        ids: ["n-1"],
        sessionIds: ["s-1"],
        cardIds: ["c-1"],
        executionIds: ["e-1"],
      }),
    );

    const settledCard: ApprovalCard = {
      id: "card-settled-42",
      session_id: "s-1",
      kind: "email.send",
      account: "rowan@example.com",
      summary: "Send note to Priya",
      status: "sent",
      lifecycle: { status: "sent" },
      edited: false,
      body: {
        kind: "email.send",
        email: {
          to: ["priya@acme.com"],
          cc: [],
          bcc: [],
          subject: "Hi",
          body: "Hello",
          thread_id: null,
        },
      },
      proposed_at: 1000,
      click_only: false,
      yes_word: "Send",
      place: "approvals",
      category: "answer",
    };

    act(() => {
      engine.publish("s-1", "approval.update", { card: settledCard });
    });

    await waitFor(() => expect(dismissed).toContainEqual({ cardIds: ["card-settled-42"] }));
  });

  it("updates stuck routine reconnect alerts from BringingTab via sync.set_reconnect_alerts", async () => {
    const engine = new FakeEngine();
    const sync = attachSyncHandlers(engine);
    const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
    const section = await settingsTo(user, "What Atlas brings");

    const group = await within(section).findByRole("radiogroup", {
      name: "Stuck routine reconnect alerts",
    });
    expect(within(group).getByRole("radio", { name: "Off" })).toHaveAttribute(
      "aria-checked",
      "true",
    );

    await user.click(within(group).getByRole("radio", { name: "Slack DM" }));

    await waitFor(() =>
      expect(within(group).getByRole("radio", { name: "Slack DM" })).toHaveAttribute(
        "aria-checked",
        "true",
      ),
    );
    await waitFor(() =>
      expect(sync.calls.some((call) => call.method === "sync.set_reconnect_alerts")).toBe(true),
    );
    const last = sync.calls.filter((call) => call.method === "sync.set_reconnect_alerts").at(-1);
    expect(last?.params).toMatchObject({ channel: "slack", target: null });
  });

  it("renders a Pinned section at the top of Make Gallery when a Library piece is pinned", async () => {
    const engine = new FakeEngine();
    const sync = attachSyncHandlers(engine);
    publish(engine, { id: "file-a", name: "Quarterly plan.pptx", kind: "office" });
    publish(engine, { id: "file-b", name: "Harbour.png", kind: "image" });

    const { user } = await openMake(engine);
    await waitFor(() => expect(tiles()).toHaveLength(2));
    expect(screen.queryByRole("region", { name: "Pinned" })).toBeNull();

    const planTile = screen.getByRole("button", { name: /^Quarterly plan\.pptx,/ }).closest("li");
    expect(planTile).not.toBeNull();
    await user.click(within(planTile as HTMLElement).getByRole("button", { name: "Pin item" }));

    const pinnedSection = await screen.findByRole("region", { name: "Pinned" });
    expect(
      within(pinnedSection).getByRole("button", { name: /^Quarterly plan\.pptx,/ }),
    ).toBeVisible();
    // Pinned item appears only once (omitted from Today/Earlier shelves).
    expect(screen.getAllByRole("button", { name: /^Quarterly plan\.pptx,/ })).toHaveLength(1);

    await waitFor(() =>
      expect(sync.calls.some((call) => call.method === "sync.set_pin")).toBe(true),
    );
    const pinCall = sync.calls.find((call) => call.method === "sync.set_pin");
    expect(pinCall?.params).toMatchObject({ kind: "library", item_id: "file-a", pinned: true });
  });

  it("closes matching browser notifications in webAlerts.dismiss", async () => {
    const closed: string[] = [];
    class FakeWebNotification {
      static permission = "granted";
      onclick: (() => void) | null = null;
      onclose: (() => void) | null = null;
      readonly tag: string;
      constructor(_title: string, options: { tag?: string }) {
        this.tag = options.tag ?? "";
      }
      close() {
        closed.push(this.tag);
        this.onclose?.();
      }
    }
    vi.stubGlobal("Notification", FakeWebNotification);
    const visibility = Object.getOwnPropertyDescriptor(document, "visibilityState");
    Object.defineProperty(document, "visibilityState", {
      value: "hidden",
      configurable: true,
    });
    try {
      const alerts = webAlerts(async () => "web-device");
      await alerts.show({
        id: "web-n-1",
        task_id: "t-1",
        session_id: "sess-1",
        execution_id: "exec-1",
        card_id: "card-1",
        meeting_id: null,
        document_id: null,
        person_id: null,
        kind: "approval",
        heading: "Approve invoice",
        created_at: 1,
      });
      alerts.dismiss?.({ cardIds: ["card-1"] });
      expect(closed).toEqual(["web-n-1"]);
    } finally {
      if (visibility) Object.defineProperty(document, "visibilityState", visibility);
    }
  });

  it("merges read cursors monotonically and keeps sync-state stores coherent offline", async () => {
    const merged = mergeSeen(
      { since: 200, at: { s1: 300, s2: 100 } },
      {
        seen_baseline: 150,
        seen_cursors: { s1: 250, s2: 400, s3: 500 },
        pinned_sessions: [],
        pinned_library: [],
        reconnect_alert_channel: "none",
        reconnect_alert_target: null,
      },
    );
    expect(merged).toEqual({ since: 200, at: { s1: 300, s2: 400, s3: 500 } });

    await syncMarkSessionRead(null, "s1", 350, 200);
    expect($syncState.get().seen_cursors.s1).toBe(350);
    expect($pinnedLibrary.get()).toEqual([]);

    // connectSync cleanly tears down without crashing when closed.
    const { EngineClient } = await import("../../src/shared/engine-client");
    const client = new EngineClient({ address: async () => null });
    const stop = connectSync(client);
    stop();
  });
});
