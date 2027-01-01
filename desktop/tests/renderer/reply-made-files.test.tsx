// ReplyView post-run sessionFiles fetch: cancellation, failure, and unmount safety.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { EngineContext } from "../../src/renderer/api/engine-context";
import {
  type SessionFile,
  type SessionFiles,
  sessionFilesKey,
} from "../../src/renderer/api/session-files";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import { ReplyView } from "../../src/renderer/app/session/ReplyView";
import { createChat, type Reply } from "../../src/renderer/store/chat";
import { createMadeFiles } from "../../src/renderer/store/made-files";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { createSessionList } from "../../src/renderer/store/sessions";
import { createSidePane, SidePaneContext } from "../../src/renderer/store/side-pane";
import { createUnsent } from "../../src/renderer/store/unsent";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";
import { applyTestSources, installNullSources } from "./test-sources";

const SESSION_ID = "session-1";

const EMPTY_FILES: SessionFiles = { files: [], homeProjects: new Set() };

const SAMPLE_FILE: SessionFile = {
  id: "file-1",
  name: "summary.pdf",
  kind: "pdf",
  bytes: 1024,
  mediaType: "application/pdf",
  sourcePath: "~/summary.pdf",
  replyId: "s1",
  madeAt: 1_760_000_000,
  driveFile: null,
  driveRemoved: false,
  unfinished: null,
  plan: false,
};

function makeReply(status: Reply["status"]): Reply {
  return {
    id: "reply-1",
    role: "atlas",
    parts: [{ kind: "text", text: "Done." }],
    status,
    error: null,
    note: null,
    thought: null,
    thoughts: [],
    thoughtSeconds: null,
    thoughtStartedAt: null,
    handoff: null,
    sentAt: Date.now(),
    changedAt: Date.now(),
    rating: null,
    callIds: [],
    waiting: null,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function mountReply(sessionFiles: (sessionId: string) => Promise<SessionFiles>) {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const engine = new EngineClient({ address: async () => null });
  installNullSources(engine);
  applyTestSources(engine, { sessionFiles });

  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  queries.setQueryData(sessionFilesKey(SESSION_ID), EMPTY_FILES);

  const chat = createChat(engine);
  chat.attach(SESSION_ID);

  const pane = createSidePane();
  const stores = {
    chat,
    sessions: createSessionList(engine, { queries }),
    unsent: createUnsent(),
    madeFiles: createMadeFiles(),
  };

  const wrap = (reply: Reply) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={engine}>
        <NavigatorContext value={createNavigator("session")}>
          <SidePaneContext value={pane}>
            <ChatContext value={stores}>
              <ReplyView reply={reply} newest rating={null} askAgain={null} />
            </ChatContext>
          </SidePaneContext>
        </NavigatorContext>
      </EngineContext>
    </QueryClientProvider>
  );

  const view = render(wrap(makeReply("streaming")));
  return {
    queries,
    pane,
    finishStreaming: () => view.rerender(wrap(makeReply("complete"))),
    unmount: view.unmount,
  };
}

async function flushPromises() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
}

describe("ReplyView post-run sessionFiles fetch", () => {
  it("does not emit an unhandled rejection when sessionFiles is invalidated mid-flight", async () => {
    const unhandled: unknown[] = [];
    const onProcessRejection = (reason: unknown) => {
      unhandled.push(reason);
    };
    const onWindowRejection = (event: PromiseRejectionEvent) => {
      unhandled.push(event.reason);
      event.preventDefault();
    };
    process.on("unhandledRejection", onProcessRejection);
    window.addEventListener("unhandledrejection", onWindowRejection);

    const first = deferred<SessionFiles>();
    const second = deferred<SessionFiles>();
    let calls = 0;
    const sessionFiles = vi.fn(() => {
      calls += 1;
      return calls === 1 ? first.promise : second.promise;
    });

    try {
      const { queries, finishStreaming } = mountReply(sessionFiles);

      await act(async () => {
        finishStreaming();
      });
      expect(sessionFiles).toHaveBeenCalledTimes(1);

      await act(async () => {
        void queries.invalidateQueries({ queryKey: sessionFilesKey(SESSION_ID) });
      });

      first.resolve(EMPTY_FILES);
      second.resolve(EMPTY_FILES);
      await flushPromises();

      expect(unhandled).toEqual([]);
    } finally {
      process.off("unhandledRejection", onProcessRejection);
      window.removeEventListener("unhandledrejection", onWindowRejection);
    }
  });

  it("does not emit an unhandled rejection when sessionFiles fails", async () => {
    const unhandled: unknown[] = [];
    const onProcessRejection = (reason: unknown) => {
      unhandled.push(reason);
    };
    const onWindowRejection = (event: PromiseRejectionEvent) => {
      unhandled.push(event.reason);
      event.preventDefault();
    };
    process.on("unhandledRejection", onProcessRejection);
    window.addEventListener("unhandledrejection", onWindowRejection);

    const request = deferred<SessionFiles>();
    const sessionFiles = vi.fn(() => request.promise);

    try {
      const { finishStreaming } = mountReply(sessionFiles);

      await act(async () => {
        finishStreaming();
      });
      expect(sessionFiles).toHaveBeenCalledTimes(1);

      request.reject(new Error("engine offline"));
      await flushPromises();

      expect(unhandled).toEqual([]);
    } finally {
      process.off("unhandledRejection", onProcessRejection);
      window.removeEventListener("unhandledrejection", onWindowRejection);
    }
  });

  it("does not offer a file to the side pane after ReplyView unmounts", async () => {
    const request = deferred<SessionFiles>();
    const sessionFiles = vi.fn(() => request.promise);

    const { pane, finishStreaming, unmount } = mountReply(sessionFiles);
    const offerSpy = vi.spyOn(pane, "offer");

    await act(async () => {
      finishStreaming();
    });
    expect(sessionFiles).toHaveBeenCalledTimes(1);

    unmount();
    request.resolve({ files: [SAMPLE_FILE], homeProjects: new Set() });
    await flushPromises();

    expect(offerSpy).not.toHaveBeenCalled();
  });
});
