// How much Code's Changes pane redraws while Atlas's reply streams beside it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { atom } from "nanostores";
import { expect, it, vi } from "vitest";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { ChatContext, type ChatStores } from "../../src/renderer/app/session/chat-context";
import { CodeWorkspacePane } from "../../src/renderer/app/session/CodeWorkspacePane";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "../renderer/fake-bridge";
import { FakeComputer } from "../renderer/fake-grants";
import { startCounting, stopCounting } from "./render-counter";

const DIFF = "--- a/a.ts\n+++ b/a.ts\n@@ -1,1 +1,2 @@\n const a = 1;\n+const b = 2;";

it("leaves the diff alone while a reply streams", async () => {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  const answer = async (method: string) =>
    method === "code_git.status"
      ? { root: "/work", branch: "main", files: [{ path: "a.ts", status: "M", unstaged: true }] }
      : method === "code_git.diff"
        ? { root: "/work", diff: DIFF }
        : {};
  vi.spyOn(client, "request").mockImplementation(answer as never);
  vi.spyOn(client, "once").mockImplementation(answer as never);
  const $chat = atom({ sessionId: "code-1", messages: [], connection: "open", words: "" });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <EngineContext value={client}>
        <ChatContext value={{ chat: { $chat } } as unknown as ChatStores}>
          <CodeWorkspacePane sessionId="code-1" initialTab="changes" />
        </ChatContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  await screen.findByText("+const b = 2;");

  startCounting();
  for (const words of ["Acme", "Acme renews", "Acme renews in March"])
    act(() => $chat.set({ ...$chat.get(), words }));
  const { components } = stopCounting();

  expect(components.CodeWorkspacePane).toBe(3);
  expect(components.DiffHunkBlock).toBeUndefined();
});
