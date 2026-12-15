// Integration tests for the in-chat 1Password Brokered login card: live 10-minute countdown,
// 1-5 requested logins, password-masked handoff that clears secrets immediately, [data-working]
// Plum filling state, Ink-on-Chalk settled receipt, fallback/decline, and error recovery.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type {
  OnePasswordLoginCardView,
  OnePasswordRequestedLogin,
} from "../../src/renderer/api/onepassword";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

interface OnePasswordTestController {
  cards: OnePasswordLoginCardView[];
  pushCard: (card: OnePasswordLoginCardView) => void;
  requests: { method: string; params: unknown }[];
  holdAnswer: boolean;
}

function installOnePasswordFake(engine: FakeEngine): OnePasswordTestController {
  const controller: OnePasswordTestController = {
    cards: [],
    requests: [],
    holdAnswer: false,
    pushCard: (card) => {
      const idx = controller.cards.findIndex((existing) => existing.id === card.id);
      if (idx >= 0) controller.cards[idx] = structuredClone(card);
      else controller.cards.push(structuredClone(card));
      Reflect.apply(engine.publish, engine, [
        card.session_id,
        "onepassword.login_request",
        { request: structuredClone(card) },
      ]);
    },
  };

  Reflect.set(
    engine.handlers,
    "onepassword.status",
    (_params: unknown, { answer }: { answer: (res: unknown) => void }) => {
      answer({
        connected: true,
        mode: "brokered_oauth",
        account_label: "work@example.com",
        app_version: "8.12.0",
        auto_fill: false,
        active_leases: controller.cards.filter((c) => c.status === "approved").length,
        detected_on_device: true,
        detected_platform: "linux",
        pairing_error: null,
      });
    },
  );
  Reflect.set(
    engine.handlers,
    "onepassword.device_detected",
    (_params: unknown, { answer }: { answer: (res: unknown) => void }) => {
      answer({
        connected: true,
        mode: "brokered_oauth",
        account_label: "work@example.com",
        app_version: "8.12.0",
        auto_fill: false,
        active_leases: 0,
        detected_on_device: true,
        detected_platform: "linux",
        pairing_error: null,
      });
    },
  );
  Reflect.set(
    engine.handlers,
    "onepassword.list_requests",
    (params: { session_id?: string | null }, { answer }: { answer: (res: unknown) => void }) => {
      const list = params.session_id
        ? controller.cards.filter((card) => card.session_id === params.session_id)
        : controller.cards;
      answer({ requests: structuredClone(list) });
    },
  );
  Reflect.set(
    engine.handlers,
    "onepassword.approve_login",
    (params: { request_id: string }, { answer }: { answer: (res: unknown) => void }) => {
      controller.requests.push({ method: "onepassword.approve_login", params });
      if (controller.holdAnswer) return;
      const existing = controller.cards.find((card) => card.id === params.request_id);
      if (!existing) return answer({ request: null });
      const updated: OnePasswordLoginCardView = {
        ...existing,
        status: "filling",
        updated_at: Math.floor(Date.now() / 1000),
      };
      controller.pushCard(updated);
      answer({ request: structuredClone(updated) });
    },
  );
  Reflect.set(
    engine.handlers,
    "onepassword.decline_login",
    (
      params: { request_id: string; fallback_to_form?: boolean },
      { answer }: { answer: (res: unknown) => void },
    ) => {
      controller.requests.push({ method: "onepassword.decline_login", params });
      const existing = controller.cards.find((card) => card.id === params.request_id);
      if (!existing) return answer({ request: null });
      const updated: OnePasswordLoginCardView = {
        ...existing,
        status: "declined",
        error_code: params.fallback_to_form ? "fallback_to_form" : null,
        updated_at: Math.floor(Date.now() / 1000),
      };
      controller.pushCard(updated);
      answer({ request: structuredClone(updated) });
    },
  );
  Reflect.set(
    engine.handlers,
    "onepassword.retry_fill",
    (params: { request_id: string }, { answer }: { answer: (res: unknown) => void }) => {
      controller.requests.push({ method: "onepassword.retry_fill", params });
      const existing = controller.cards.find((card) => card.id === params.request_id);
      if (!existing) return answer({ request: null });
      const updated: OnePasswordLoginCardView = {
        ...existing,
        status: "filling",
        error_code: null,
        error_message: null,
        updated_at: Math.floor(Date.now() / 1000),
      };
      controller.pushCard(updated);
      answer({ request: structuredClone(updated) });
    },
  );
  return controller;
}

const FIVE_LOGINS: OnePasswordRequestedLogin[] = [
  {
    site: "github.com",
    origin: "https://github.com",
    label: "GitHub Work",
    parts: ["username", "password", "totp"],
  },
  {
    site: "linear.app",
    origin: "https://linear.app",
    label: "Linear SSO",
    parts: ["username", "password"],
  },
  {
    site: "aws.amazon.com",
    origin: "https://aws.amazon.com",
    label: "AWS Console",
    parts: ["username", "password", "totp"],
  },
  {
    site: "stripe.com",
    origin: "https://dashboard.stripe.com",
    label: "Stripe Dashboard",
    parts: ["username", "password"],
  },
  {
    site: "figma.com",
    origin: "https://figma.com",
    label: "Figma Team",
    parts: ["username", "password"],
  },
];

function makeCard(
  sessionId: string,
  overrides: Partial<OnePasswordLoginCardView> = {},
): OnePasswordLoginCardView {
  const nowSec = Math.floor(Date.now() / 1000);
  return {
    id: "op-card-1",
    session_id: sessionId,
    task_id: null,
    tool_call_id: "call-op-1",
    goal: "Sign in to project tools for deployment audit",
    reason: "Atlas needs read-only access to deployment dashboards without saving passwords.",
    logins: FIVE_LOGINS.slice(0, 1),
    status: "pending",
    expires_at: nowSec + 599,
    error_code: null,
    error_message: null,
    created_at: nowSec,
    updated_at: nowSec,
    ...overrides,
  };
}

async function openCard(
  overrides: Partial<OnePasswordLoginCardView> = {},
  options: { nowMs?: number } = {},
) {
  if (options.nowMs !== undefined) {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(options.nowMs);
  }
  const engine = new FakeEngine();
  const op = installOnePasswordFake(engine);
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Check deployment settings with @1Password{Enter}");
  const run = await engine.nextRun();
  const card = makeCard(run.sessionId, overrides);
  await engineDoes(() => {
    op.pushCard(card);
    run.complete("");
  });
  const region = within(await screen.findByRole("region", { name: card.goal }));
  return { ...opened, engine, op, run, card, region };
}

afterEach(() => {
  vi.useRealTimers();
});

it("renders header, live countdown pill ticking via useNow, 1-5 logins, and zero-vault copy", async () => {
  const baseNow = new Date(2026, 11, 15, 14, 0, 0).getTime();
  const baseSec = Math.floor(baseNow / 1000);
  const { region } = await openCard(
    {
      logins: FIVE_LOGINS,
      expires_at: baseSec + 599,
    },
    { nowMs: baseNow },
  );

  expect(region.getByText(/1Password\s*·\s*Brokered login/)).toBeVisible();
  const initialPill = region.getByText(/^Expires in \d+m \d{2}s$/);
  const initialText = initialPill.textContent ?? "";
  expect(initialText).toMatch(/^Expires in 9m 5[89]s$/);
  expect(region.getByText("Sign in to project tools for deployment audit")).toBeVisible();
  expect(
    region.getByText(
      "Atlas needs read-only access to deployment dashboards without saving passwords.",
    ),
  ).toBeVisible();
  expect(
    region.getByText(
      "Filled directly into the browser. Atlas never saves or sees these passwords.",
    ),
  ).toBeVisible();

  for (const login of FIVE_LOGINS) {
    expect(region.getByText(login.label)).toBeVisible();
  }
  expect(region.getAllByText("Username").length).toBeGreaterThanOrEqual(5);
  expect(region.getAllByText("Password").length).toBeGreaterThanOrEqual(5);
  expect(region.getAllByText("One-time code").length).toBe(2);

  await act(async () => {
    await vi.advanceTimersByTimeAsync(2_000);
  });
  await waitFor(() => {
    const nextText = region.getByText(/^Expires in \d+m \d{2}s$/).textContent ?? "";
    expect(nextText).not.toBe(initialText);
  });
});

it("handles Approve in 1Password masked handoff, wipes state, shows Plum [data-working], and settles Ink-on-Chalk", async () => {
  const { user, engine, op, card, region } = await openCard();

  await user.click(region.getByRole("button", { name: "Approve in 1Password" }));

  const usernameInput = region.getByLabelText("GitHub Work Username");
  const passwordInput = region.getByLabelText("GitHub Work Password");
  const totpInput = region.getByLabelText("GitHub Work One-time code");

  expect(usernameInput).toHaveAttribute("type", "password");
  expect(passwordInput).toHaveAttribute("type", "password");
  expect(totpInput).toHaveAttribute("type", "password");
  expect(usernameInput).toHaveAttribute("data-private");
  expect(passwordInput).toHaveAttribute("data-private");
  expect(totpInput).toHaveAttribute("data-private");

  await user.type(usernameInput, "alice-dev");
  await user.type(passwordInput, "super-secret-value-99");
  await user.type(totpInput, "482910");
  await user.click(region.getByRole("button", { name: "Confirm & fill" }));

  await waitFor(() => expect(op.requests).toHaveLength(1));
  expect(op.requests[0]).toEqual({
    method: "onepassword.approve_login",
    params: {
      request_id: card.id,
      credentials: [
        {
          origin: "https://github.com",
          username: "alice-dev",
          password: "super-secret-value-99",
          totp: "482910",
        },
      ],
    },
  });
  expect(document.body.textContent).not.toContain("super-secret-value-99");
  const nonApproveRequests = engine.requests.filter(
    (req) => String(req.method) !== "onepassword.approve_login",
  );
  expect(JSON.stringify(nonApproveRequests)).not.toContain("super-secret-value-99");

  await waitFor(() => {
    expect(document.querySelector("[data-working]")).not.toBeNull();
  });

  await engineDoes(() => {
    op.pushCard({ ...card, status: "filled" });
  });

  await waitFor(() => {
    expect(
      within(screen.getByRole("region", { name: card.goal })).getByRole("status"),
    ).toHaveTextContent("Filled via 1Password");
  });
  expect(document.querySelector("[data-working]")).toBeNull();
});

it("supports Use login form instead and Decline actions", async () => {
  const first = await openCard({ id: "op-card-form", goal: "Open billing portal" });
  await first.user.click(first.region.getByRole("button", { name: "Use login form instead" }));
  await waitFor(() => expect(first.op.requests).toHaveLength(1));
  expect(first.op.requests[0]).toEqual({
    method: "onepassword.decline_login",
    params: { request_id: "op-card-form", fallback_to_form: true },
  });
});

it("declines cleanly without form fallback when Decline is clicked", async () => {
  const { user, op, region } = await openCard({
    id: "op-card-decline",
    goal: "Open analytics portal",
  });
  await user.click(region.getByRole("button", { name: "Decline" }));
  await waitFor(() => expect(op.requests).toHaveLength(1));
  expect(op.requests[0]).toEqual({
    method: "onepassword.decline_login",
    params: { request_id: "op-card-decline", fallback_to_form: false },
  });
});

it("shows Wake extension & retry for extension_sleeping and calls retry_fill", async () => {
  const { user, op, card, region } = await openCard({
    id: "op-card-sleep",
    status: "failed",
    error_code: "extension_sleeping",
    error_message: "The 1Password browser extension did not respond.",
  });

  expect(region.getByText("Extension sleeping")).toBeVisible();
  const retryButton = region.getByRole("button", { name: "Wake extension & retry" });
  await user.click(retryButton);

  await waitFor(() => expect(op.requests).toHaveLength(1));
  expect(op.requests[0]).toEqual({
    method: "onepassword.retry_fill",
    params: { request_id: card.id },
  });
});

it("shows 10-minute approval expired copy when expired or approval_expired", async () => {
  const { op, card, region } = await openCard();

  await engineDoes(() => {
    op.pushCard({
      ...card,
      status: "expired",
      error_code: "approval_expired",
    });
  });

  await waitFor(() => {
    expect(
      region.getByText("10-minute approval expired. Ask Atlas to request access again."),
    ).toBeVisible();
  });
  expect(region.queryByRole("button", { name: "Approve in 1Password" })).toBeNull();
});

it("shows reconnect guidance when a pairing error occurs", async () => {
  const { region } = await openCard({
    status: "failed",
    error_code: "pairing_failed",
    error_message: "Relay pairing token was revoked.",
  });

  expect(region.getByText("Relay pairing token was revoked.")).toBeVisible();
  expect(region.getByText(/Settings\s*›\s*Connectors/i)).toBeVisible();
  expect(region.getByRole("button", { name: "Open Connectors" })).toBeVisible();
});
