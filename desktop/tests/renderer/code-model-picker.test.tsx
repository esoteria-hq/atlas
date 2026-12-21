// Populated Model and cross-family Fusion Reviewer picker tests (`code_session.models`).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodeSessionView, RpcMethod } from "../../src/contract/generated";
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

function startPickerEngine() {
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
      return Promise.resolve({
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
      });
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
    const gptOption = within(modelGroup).getByRole("menuitemradio", { name: /GPT-5\.4/ });
    expect(gptOption).toHaveTextContent("ChatGPT plan");
    await user.click(gptOption);
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", model_override: "gpt-5.4" }),
    );

    // Reopen and verify Reviewer sorts cross-family Fusion models before same-family Claude.
    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    const menuItems = await screen.findAllByRole("menuitem");
    const reviewerLabels = menuItems.map((el) => el.textContent ?? "");
    const gptIdx = reviewerLabels.findIndex((text) => text.includes("GPT-5.4"));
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
});
