// Populated Model and cross-family Fusion Reviewer picker tests (`code_session.models`).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  CodeSessionModelsResult,
  CodeSessionView,
  RpcMethod,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { useCodeSessionControls } from "../../src/renderer/app/session/CodeComposerControls";
import { ModelEffortPicker } from "../../src/renderer/app/session/CodeModelPicker";
import { ToastHost } from "../../src/renderer/components/toast";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

const SESSION: CodeSessionView = {
  session_id: "s1",
  workspace_root: "/work/atlas",
  approval_mode: "ask",
  branch: "main",
  repo: "atlas",
};

const DEFAULT_CATALOG: CodeSessionModelsResult = {
  default_model: "claude-sonnet",
  default_label: "claude-sonnet",
  default_source_label: "Claude plan",
  suggested_advisor_model: "gpt-5.4",
  models: [
    {
      id: "claude-opus-5-5",
      label: "Claude Opus 5.5",
      family: "claude",
      source: "subscription_claude",
      source_label: "Claude plan",
      is_default: false,
    },
    {
      id: "gpt-5.4",
      label: "GPT-5.4",
      family: "openai",
      source: "subscription_chatgpt",
      source_label: "ChatGPT plan",
      is_default: false,
    },
    {
      id: "gemini-4-hydrogen",
      label: "Gemini 4 Hydrogen",
      family: "gemini",
      source: "api_key",
      source_label: "Gemini API",
      is_default: false,
    },
  ],
  subscriptions: [
    {
      name: "claude",
      role: "primary",
      cli_available: true,
      native_harness: true,
      external_harness: "claude_code",
      cooling_down: false,
      resets_at: null,
      active_fallback: null,
    },
    {
      name: "chatgpt",
      role: "backup",
      cli_available: true,
      native_harness: true,
      external_harness: "codex",
      cooling_down: false,
      resets_at: null,
      active_fallback: null,
    },
  ],
};

function startPickerEngine(catalog: CodeSessionModelsResult = DEFAULT_CATALOG) {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  const reads: { method: string; params: unknown }[] = [];
  const writes: { method: string; params: Record<string, unknown> }[] = [];
  vi.spyOn(client, "request").mockImplementation(((method: RpcMethod, params: unknown) => {
    reads.push({ method, params });
    if (method === "model_key.get") return Promise.resolve({ model: "claude-sonnet" });
    if (method === "code_session.models") {
      return Promise.resolve(catalog);
    }
    return Promise.reject(new Error(`unmocked ${method}`));
  }) as never);
  vi.spyOn(client, "once").mockImplementation(((
    method: string,
    params: Record<string, unknown>,
  ) => {
    writes.push({ method, params });
    return Promise.resolve({ session: { ...SESSION, ...params } });
  }) as never);
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        {children}
        <ToastHost />
      </EngineContext>
    </QueryClientProvider>
  );
  return { wrapper, reads, writes };
}

function WiredPicker({ session = SESSION }: { session?: CodeSessionView }) {
  const { onUpdate } = useCodeSessionControls(session.session_id);
  return <ModelEffortPicker codeSession={session} showReviewer onUpdate={onUpdate} />;
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CodeModelPicker", () => {
  it("lazily populates clickable models and cross-family Fusion reviewers", async () => {
    const { wrapper, reads, writes } = startPickerEngine();
    const user = userEvent.setup();
    render(<WiredPicker />, { wrapper });

    expect(reads.some((call) => call.method === "code_session.models")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    await waitFor(() =>
      expect(reads.some((call) => call.method === "code_session.models")).toBe(true),
    );

    // 1-click switch to ChatGPT plan model from Model radio group.
    const modelGroup = await screen.findByRole("group", { name: "Model" });
    expect(within(modelGroup).getByText("Subscriptions · 2")).toBeInTheDocument();
    expect(within(modelGroup).getByText("Other models · 1")).toBeInTheDocument();
    const gptOption = within(modelGroup).getByRole("menuitemradio", { name: /GPT-5\.4/ });
    expect(gptOption).toHaveTextContent("ChatGPT plan");
    await user.click(gptOption);
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", model_override: "gpt-5.4" }),
    );

    // Reopen and verify Auto (Fusion) shows friendly label + plan,
    // and Reviewer sorts cross-family first.
    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    const menuItems = await screen.findAllByRole("menuitem");
    const reviewerLabels = menuItems.map((el) => el.textContent ?? "");
    const autoItem = reviewerLabels.find((text) => text.startsWith("Auto (Fusion)"));
    expect(autoItem).toContain("Auto (Fusion) · GPT-5.4");
    expect(autoItem).toContain("ChatGPT plan");

    const gptIdx = reviewerLabels.findIndex(
      (text) => !text.startsWith("Auto (Fusion)") && text.includes("GPT-5.4"),
    );
    const geminiIdx = reviewerLabels.findIndex((text) => text.includes("Gemini 4 Hydrogen"));
    const claudeIdx = reviewerLabels.findIndex((text) => text.includes("Claude Opus 5.5"));
    expect(gptIdx).toBeGreaterThan(-1);
    expect(geminiIdx).toBeGreaterThan(-1);
    expect(claudeIdx).toBeGreaterThan(gptIdx);
    expect(claudeIdx).toBeGreaterThan(geminiIdx);
    expect(reviewerLabels[gptIdx]).toContain("Fusion · ChatGPT plan");

    const gptReviewer = menuItems[gptIdx];
    expect(gptReviewer).toBeDefined();
    if (gptReviewer) await user.click(gptReviewer);
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", advisor_model: "gpt-5.4" }),
    );
  });

  it("shows subscription cooldown, active fallback, and external harness Fusion pairing", async () => {
    const extCatalog: CodeSessionModelsResult = {
      default_model: "",
      default_label: "Claude Code's own",
      default_source_label: "",
      suggested_advisor_model: "gpt-6-luna",
      models: [
        {
          id: "claude-opus-5-5",
          label: "Claude Opus 5.5",
          family: "claude",
          source: "subscription_claude",
          source_label: "Claude plan (cooling down)",
          is_default: false,
        },
      ],
      subscriptions: [
        {
          name: "claude",
          role: "primary",
          cli_available: true,
          native_harness: true,
          external_harness: "claude_code",
          cooling_down: true,
          resets_at: null,
          active_fallback: "chatgpt",
        },
        {
          name: "chatgpt",
          role: "backup",
          cli_available: true,
          native_harness: true,
          external_harness: "codex",
          cooling_down: false,
          resets_at: null,
          active_fallback: null,
        },
      ],
    };
    const { wrapper } = startPickerEngine(extCatalog);
    const user = userEvent.setup();
    render(
      <WiredPicker
        session={{
          ...SESSION,
          harness: "claude_code",
          advisor_model: "auto",
          suggested_advisor_model: "gpt-6-luna",
        }}
      />,
      { wrapper },
    );

    await user.click(screen.getByRole("button", { name: "Model and effort" }));

    const modelGroup = await screen.findByRole("group", { name: "Model" });
    expect(within(modelGroup).getByText("Subscriptions · 1")).toBeInTheDocument();
    const opusOption = within(modelGroup).getByRole("menuitemradio", { name: /Claude Opus 5\.5/ });
    expect(opusOption).toHaveTextContent("Claude plan · cooling down");

    expect(await screen.findByText("Cooling down · using ChatGPT plan")).toBeInTheDocument();

    const menuItems = await screen.findAllByRole("menuitem");
    const autoLabel = menuItems
      .map((el) => el.textContent ?? "")
      .find((text) => text.startsWith("Auto (Fusion)"));
    expect(autoLabel).toContain("Auto (Fusion) · GPT-6 Luna");
    expect(autoLabel).toContain("ChatGPT plan");
  });

  it("tags Gemini plan models and renders reset time when a subscription is cooling down", async () => {
    const resetsAt = new Date(2026, 11, 24, 15, 30, 0).getTime() / 1000;
    const geminiCatalog: CodeSessionModelsResult = {
      default_model: "",
      default_label: "Antigravity's own",
      default_source_label: "Gemini plan (Antigravity)",
      suggested_advisor_model: "gpt-6-luna",
      models: [
        {
          id: "gemini-4-hydrogen",
          label: "Gemini 4 Hydrogen",
          family: "gemini",
          source: "subscription_gemini",
          source_label: "Gemini plan (Antigravity)",
          is_default: false,
        },
      ],
      subscriptions: [
        {
          name: "chatgpt",
          role: "primary",
          cli_available: true,
          native_harness: true,
          external_harness: "codex",
          cooling_down: true,
          resets_at: resetsAt,
          active_fallback: null,
        },
        {
          name: "gemini",
          role: "program",
          cli_available: true,
          native_harness: false,
          external_harness: "antigravity",
          cooling_down: false,
          resets_at: null,
          active_fallback: null,
        },
      ],
    };
    const { wrapper } = startPickerEngine(geminiCatalog);
    const user = userEvent.setup();
    render(
      <WiredPicker
        session={{
          ...SESSION,
          harness: "antigravity",
          advisor_model: "auto",
          suggested_advisor_model: "gpt-6-luna",
        }}
      />,
      { wrapper },
    );

    await user.click(screen.getByRole("button", { name: "Model and effort" }));

    const modelGroup = await screen.findByRole("group", { name: "Model" });
    const geminiOption = within(modelGroup).getByRole("menuitemradio", {
      name: /Gemini 4 Hydrogen/,
    });
    expect(geminiOption).toHaveTextContent("Gemini plan");
    expect(await screen.findByText("Cooling down · resets 3:30 pm")).toBeInTheDocument();

    const menuItems = await screen.findAllByRole("menuitem");
    const autoLabel = menuItems
      .map((el) => el.textContent ?? "")
      .find((text) => text.startsWith("Auto (Fusion)"));
    expect(autoLabel).toContain("Auto (Fusion) · GPT-6 Luna");
    expect(autoLabel).toContain("ChatGPT plan · cooling down");
  });
});
