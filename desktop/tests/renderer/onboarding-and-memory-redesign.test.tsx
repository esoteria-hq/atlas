// End-to-end verification for the redesigned Onboarding (model, effort, official brand marks, and
// clean permissions without infinite polling) and Memory (top add bar, filter pills, row edit).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import { describe, expect, it, vi } from "vitest";
import type { MemoryPointItem } from "../../src/renderer/api/memory";
import type { ServerConnection } from "../../src/preload/bridge";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { MODEL_KEY } from "../../src/renderer/api/model-key";
import { KeyForm } from "../../src/renderer/app/settings/KeyForm";
import { ReachContext } from "../../src/renderer/store/reach";
import { ALREADY_DONE, EngineClient } from "../../src/shared/engine-client";
import type { Reach } from "../../src/shared/reach";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { FakeMemory, NO_FILES } from "./fake-memory";
import { FakeSelfHosting } from "./fake-self-hosting";
import { openMainWindow, searchTo } from "./open-main-window";

const SELF_HOSTED: ServerConnection = {
  serverUrl: "http://127.0.0.1:8700",
  token: "engine-token",
  selfHosted: true,
};

describe("Onboarding redesign", () => {
  it("lets a Claude subscription user choose a custom model and Low effort before advancing", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    const computer = new FakeComputer({ onboarded: false });
    const { user } = await openMainWindow({
      server: SELF_HOSTED,
      engine,
      computer,
      platform: "darwin",
      bridge: { selfHosting: new FakeSelfHosting().bridge },
    });

    await screen.findByRole("heading", { level: 1, name: "Choose your AI" });
    const claude = screen.getByRole("listitem", { name: "Claude" });
    expect(claude.querySelector('path[fill="#D97757"]')).not.toBeNull();
    const chatgpt = screen.getByRole("listitem", { name: "ChatGPT" });
    expect(chatgpt.querySelector("svg")).not.toBeNull();

    await user.click(await within(claude).findByRole("button", { name: "Configure" }));
    await user.selectOptions(within(claude).getByLabelText("Claude model"), "__custom__");
    await user.type(within(claude).getByLabelText("Claude custom model"), "claude-opus-4-6");
    await user.click(within(claude).getByRole("radio", { name: "Low" }));
    await user.click(within(claude).getByRole("button", { name: "I understand, use Claude" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "Let Atlas in on this Mac." }),
    ).toBeVisible();
    expect(engine.modelKey.view.use).toBe("claude-subscription");
    expect(engine.modelKey.view.effort).toBe("low");
    expect(
      engine.requests.find((r) => r.method === "model_key.use_subscription")?.params,
    ).toMatchObject({
      name: "claude",
      sign_in: "program",
      model: "claude-opus-4-6",
    });
    expect(engine.requests.find((r) => r.method === "model_key.set_effort")?.params).toEqual({
      effort: "low",
    });
  });

  it("warns about Claude subscription risk, confirms before connecting, and offers Use API key instead", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    const computer = new FakeComputer({ onboarded: false });
    const { user } = await openMainWindow({
      server: SELF_HOSTED,
      engine,
      computer,
      platform: "darwin",
      bridge: { selfHosting: new FakeSelfHosting().bridge },
    });

    await screen.findByRole("heading", { level: 1, name: "Choose your AI" });
    const items = within(screen.getByRole("list", { name: "Which AI" })).getAllByRole("listitem");
    expect(items[0]?.getAttribute("aria-label")).toBe("ChatGPT");
    expect(items[1]?.getAttribute("aria-label")).toBe("Claude");

    const claude = screen.getByRole("listitem", { name: "Claude" });
    expect(within(claude).getByText("Use at your own risk")).toBeVisible();

    await user.click(await within(claude).findByRole("button", { name: "Continue" }));
    expect(within(claude).getByRole("note", { name: "Claude subscription risk" })).toBeVisible();
    expect(engine.modelKey.view.use).toBe("needs-key");

    await user.click(within(claude).getByRole("button", { name: "Use API key instead" }));
    expect(screen.getByRole("listitem", { name: "API key" })).toHaveTextContent(/key/i);

    await user.click(within(claude).getByRole("button", { name: "Continue" }));
    await user.click(within(claude).getByRole("button", { name: "I understand, use Claude" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Let Atlas in on this Mac." }),
    ).toBeVisible();
    expect(engine.modelKey.view.use).toBe("claude-subscription");
  });

  it("persists reasoning effort alongside an API key saved in onboarding", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    engine.modelKey.takes.add("sk-onboarding-test-key-9999");
    const { user } = await openMainWindow({
      server: SELF_HOSTED,
      engine,
      computer: new FakeComputer({ onboarded: false }),
      platform: "darwin",
      bridge: { selfHosting: new FakeSelfHosting().bridge },
    });

    await screen.findByRole("heading", { level: 1, name: "Choose your AI" });
    await user.click(screen.getByRole("button", { name: "Add key" }));
    await user.type(screen.getByLabelText("OpenAI key"), "sk-onboarding-test-key-9999");
    await user.click(screen.getByRole("radio", { name: "Max" }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "Let Atlas in on this Mac." }),
    ).toBeVisible();
    expect(engine.modelKey.view.use).toBe("own-key");
    expect(engine.modelKey.view.effort).toBe("max");
  });

  it("still applies reasoning effort in KeyForm when model_key.save resolves to AlreadyDone", async () => {
    const fake = new FakeEngine();
    fake.modelKey.noKeyFile();
    const shown = structuredClone(fake.modelKey.view);
    const updated = {
      ...shown,
      use: "own-key" as const,
      provider: "openai" as const,
      model: "gpt-6-luna",
      effort: "max" as const,
    };

    const client = new EngineClient({
      address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
    });
    vi.spyOn(client, "request").mockResolvedValue({ models: [], listed: false } as never);
    const onceSpy = vi.spyOn(client, "once").mockImplementation((async (method: string) => {
      if (method === "model_key.save") return ALREADY_DONE;
      if (method === "model_key.set_effort") return updated;
      return {};
    }) as never);

    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={queries}>
        <EngineContext value={client}>
          <ReachContext
            value={{
              $reach: atom<Reach>("online"),
              $pressHeld: atom(false),
              checkNow: () => new Promise<never>(() => undefined),
            }}
          >
            <KeyForm shown={shown} />
          </ReachContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    await user.type(screen.getByLabelText("OpenAI key"), "sk-retry-dedup-key-9999");
    await user.click(screen.getByRole("radio", { name: "Max" }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(onceSpy).toHaveBeenCalledWith("model_key.set_effort", { effort: "max" }),
    );
    expect(queries.getQueryData(MODEL_KEY)).toEqual(updated);
  });

  it("keeps permission icons without replacing them with checkmarks and avoids infinite grant reads", async () => {
    const computer = new FakeComputer({ onboarded: false });
    const grants = computer.bridge.grants;
    const readSpy = vi.fn(grants.read);
    const { user } = await openMainWindow({
      computer,
      platform: "darwin",
      bridge: { grants: { ...grants, read: readSpy } },
    });

    await screen.findByRole("heading", { level: 1, name: "Let Atlas in on this Mac." });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Allow: Microphone" })).toBeEnabled(),
    );
    // Initial mount makes two batched reads (core grants + browser_calls), never an infinite loop.
    expect(readSpy.mock.calls.length).toBeLessThanOrEqual(4);

    const list = screen.getByRole("list", { name: "Permissions" });
    const micRow = within(list)
      .getAllByRole("listitem")
      .find((item) => item.textContent?.includes("Microphone")) as HTMLElement;
    await user.click(within(micRow).getByRole("button", { name: "Allow: Microphone" }));
    expect(await within(micRow).findByText("Allowed")).toBeVisible();
    expect(micRow.querySelector('[data-icon="mic"]')).not.toBeNull();
  });
});

describe("Memory overview redesign", () => {
  it("places RememberBox above the list, filters by category pills, and edits a row on click", async () => {
    const points: MemoryPointItem[] = [
      {
        id: "about:1",
        group: "you",
        kind: "about",
        text: "Based in Bangalore.",
        shown: "Based in Bangalore.",
      },
      {
        id: "business:1",
        group: "remembered",
        kind: "business",
        text: "Acme pilot is 20 seats.",
        shown: "Acme pilot is 20 seats.",
      },
    ];
    const fake = new FakeMemory(points, NO_FILES);
    const { user } = await openMainWindow({ sources: fake.sources });
    await searchTo(user, "What Atlas knows");
    await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });

    const box = screen.getByLabelText("Tell Atlas something to remember");
    const aboutRow = await screen.findByRole("button", { name: "Based in Bangalore." });
    expect(box.compareDocumentPosition(aboutRow) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    await user.click(screen.getByRole("tab", { name: /Remembered/ }));
    expect(screen.queryByRole("region", { name: "You and how you work" })).toBeNull();
    expect(screen.getByRole("region", { name: "What Atlas remembers" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Acme pilot is 20 seats." }));
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Edit Fact" })).toBeVisible());
  });
});
