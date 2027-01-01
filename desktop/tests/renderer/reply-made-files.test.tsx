// ReplyView and MainWindow post-run sessionFiles fetch: cancellation recovery, rerenders, failure,
// session switches, and unmount safety.
import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, within } from "@testing-library/react";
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
import { createSidePane, fileItem, SidePaneContext } from "../../src/renderer/store/side-pane";
import { createUnsent } from "../../src/renderer/store/unsent";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, sessionLog } from "./open-session";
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

function makeReply(status: Reply["status"], overrides: Partial<Reply> = {}): Reply {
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
    ...overrides,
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

function trackUnhandledRejections() {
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
  return {
    unhandled,
    stop() {
      process.off("unhandledRejection", onProcessRejection);
      window.removeEventListener("unhandledrejection", onWindowRejection);
    },
  };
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
  const madeFiles = createMadeFiles();
  const stores = {
    chat,
    sessions: createSessionList(engine, { queries }),
    unsent: createUnsent(),
    madeFiles,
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
    chat,
    pane,
    madeFiles,
    rerenderReply: (reply: Reply) => view.rerender(wrap(reply)),
    finishStreaming: (overrides?: Partial<Reply>) =>
      view.rerender(wrap(makeReply("complete", overrides))),
    unmount: view.unmount,
  };
}

async function flushPromises() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
}

describe("ReplyView post-run sessionFiles fetch", () => {
  it("recovers when sessionFiles is invalidated mid-flight and still claims and offers the file", async () => {
    const rejections = trackUnhandledRejections();
    const first = deferred<SessionFiles>();
    const second = deferred<SessionFiles>();
    let calls = 0;
    const sessionFiles = vi.fn(() => {
      calls += 1;
      return calls === 1 ? first.promise : second.promise;
    });

    try {
      const { queries, pane, madeFiles, finishStreaming } = mountReply(sessionFiles);
      const offerSpy = vi.spyOn(pane, "offer");

      await act(async () => {
        finishStreaming();
      });
      expect(sessionFiles).toHaveBeenCalledTimes(1);

      await act(async () => {
        void queries.invalidateQueries({ queryKey: sessionFilesKey(SESSION_ID) });
      });

      first.resolve(EMPTY_FILES);
      second.resolve({ files: [SAMPLE_FILE], homeProjects: new Set() });
      await flushPromises();

      expect(rejections.unhandled).toEqual([]);
      expect(madeFiles.$claims.get()["reply-1"]).toEqual([SAMPLE_FILE.id]);
      expect(offerSpy).toHaveBeenCalledWith(SESSION_ID, fileItem(SAMPLE_FILE));
    } finally {
      rejections.stop();
    }
  });

  it("keeps the post-run file offer across rerenders when replyId reconciles and words update", async () => {
    const request = deferred<SessionFiles>();
    const sessionFiles = vi.fn(() => request.promise);

    const { pane, madeFiles, finishStreaming, rerenderReply } = mountReply(sessionFiles);
    const followSpy = vi.spyOn(pane, "follow");
    const offerSpy = vi.spyOn(pane, "offer");

    await act(async () => {
      finishStreaming();
    });
    expect(sessionFiles).toHaveBeenCalledTimes(1);

    await act(async () => {
      rerenderReply(
        makeReply("complete", {
          id: "s1",
          parts: [{ kind: "text", text: "Ready.\nMEDIA:~/summary.pdf" }],
        }),
      );
    });

    request.resolve({ files: [SAMPLE_FILE], homeProjects: new Set() });
    await flushPromises();

    expect(followSpy).toHaveBeenCalledWith(SESSION_ID, fileItem(SAMPLE_FILE));
    expect(offerSpy).toHaveBeenCalledWith(SESSION_ID, fileItem(SAMPLE_FILE));
    expect(madeFiles.$claims.get()).toEqual({});
  });

  it("supersedes a stale mid-run sessionFiles fetch when MainWindow finishes a run", async () => {
    const rejections = trackUnhandledRejections();
    const stale = deferred<SessionFiles>();
    const fresh = deferred<SessionFiles>();
    let phase: "initial" | "stale" | "fresh" = "initial";
    const sessionFiles = vi.fn(() => {
      if (phase === "initial") return Promise.resolve(EMPTY_FILES);
      if (phase === "stale") {
        phase = "fresh";
        return stale.promise;
      }
      return fresh.promise;
    });

    try {
      const engine = new FakeEngine();
      engine.stored.createdWith("existing", { chat_mode: "direct" });
      engine.seed(
        "existing",
        [
          ["rep", "Hi"],
          ["atlas", "Hello!"],
        ],
        "Existing chat",
      );
      const { user } = await openMainWindow({ engine, sources: { sessionFiles } });
      await openFromRail("Existing chat");
      await flushPromises();
      expect(sessionFiles).toHaveBeenCalled();

      await user.type(messageBox(), "Make the summary PDF{Enter}");
      const run = await engine.nextRun();
      await flushPromises();

      phase = "stale";
      const beforeStale = sessionFiles.mock.calls.length;
      await act(async () => {
        focusManager.setFocused(false);
        focusManager.setFocused(true);
      });
      expect(sessionFiles).toHaveBeenCalledTimes(beforeStale + 1);

      await engineDoes(() => {
        run.delta("Done.");
        run.complete();
      });

      expect(sessionFiles.mock.calls.length).toBeGreaterThanOrEqual(beforeStale + 2);

      await act(async () => {
        stale.resolve(EMPTY_FILES);
        fresh.resolve({ files: [SAMPLE_FILE], homeProjects: new Set() });
      });
      await flushPromises();

      expect(rejections.unhandled).toEqual([]);
      expect(await within(sessionLog()).findByText("summary.pdf")).toBeInTheDocument();
    } finally {
      focusManager.setFocused(undefined);
      rejections.stop();
    }
  });

  it("does not emit an unhandled rejection when sessionFiles fails", async () => {
    const rejections = trackUnhandledRejections();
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

      expect(rejections.unhandled).toEqual([]);
    } finally {
      rejections.stop();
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

  it("does not offer a file after chat switches to another session", async () => {
    const request = deferred<SessionFiles>();
    const sessionFiles = vi.fn(() => request.promise);

    const { chat, pane, madeFiles, finishStreaming } = mountReply(sessionFiles);
    const offerSpy = vi.spyOn(pane, "offer");

    await act(async () => {
      finishStreaming();
    });
    expect(sessionFiles).toHaveBeenCalledTimes(1);

    await act(async () => {
      chat.attach("session-2");
    });
    await act(async () => {
      request.resolve({ files: [SAMPLE_FILE], homeProjects: new Set() });
    });
    await flushPromises();

    expect(offerSpy).not.toHaveBeenCalled();
    expect(madeFiles.$claims.get()).toEqual({});
  });
});
