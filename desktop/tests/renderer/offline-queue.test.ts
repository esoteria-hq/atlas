// Offline send queue, FIFO reconnect flush, transient auto-retry, and resend/delete behavior.
import { describe, expect, it, vi } from "vitest";
import { RPC_ERROR_CODES, type SessionEvent } from "../../src/contract/generated";
import { EngineError, type EngineClient, type SocketConnectionState } from "../../src/renderer/api";
import { createChat } from "../../src/renderer/store/chat";
import { createOfflineQueue, type QueueStorage } from "../../src/renderer/store/offline-queue";
import { RequestKey } from "../../src/shared/request-keys";

function memoryStorage(initial: Record<string, string> = {}): QueueStorage {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => {
      data.set(key, value);
    },
    removeItem: (key) => {
      data.delete(key);
    },
  };
}

interface SubmittedPrompt {
  session_id: string;
  text: string;
  client_message_id: string;
}

function createFakeClient(initialState: SocketConnectionState = "open") {
  let state: SocketConnectionState = initialState;
  const stateListeners = new Set<(next: SocketConnectionState) => void>();
  const submitted: SubmittedPrompt[] = [];
  let nextMessageId = 1;
  let submitHandler: (params: SubmittedPrompt) => Promise<{ message_id: number }> = async () => ({
    message_id: nextMessageId++,
  });
  let statusHandler: (params: {
    session_id: string;
    client_message_id: string;
  }) => Promise<{ received: boolean; message_id: number | null }> = async () => ({
    received: false,
    message_id: null,
  });

  const client = {
    get state() {
      return state;
    },
    setState(next: SocketConnectionState) {
      state = next;
      for (const listener of [...stateListeners]) listener(next);
    },
    submitted,
    setSubmitHandler(fn: (params: SubmittedPrompt) => Promise<{ message_id: number }>) {
      submitHandler = fn;
    },
    setStatusHandler(
      fn: (params: {
        session_id: string;
        client_message_id: string;
      }) => Promise<{ received: boolean; message_id: number | null }>,
    ) {
      statusHandler = fn;
    },
    onState(listener: (next: SocketConnectionState) => void) {
      stateListeners.add(listener);
      return () => stateListeners.delete(listener);
    },
    onStale: () => () => undefined,
    onSession: (_sessionId: string, _listener: (event: SessionEvent) => void) => () => undefined,
    onProfileEvent: () => () => undefined,
    async request(method: string, params: Record<string, unknown>) {
      if (method === "session.resume") {
        return {
          epoch: "e1",
          latest_seq: 0,
          inflight: null,
          status_line: null,
          on_cloud_computer: false,
        };
      }
      if (method === "session.history") {
        return { messages: [], older: null };
      }
      if (method === "prompt.submit") {
        const prompt = params as unknown as SubmittedPrompt;
        submitted.push(prompt);
        return submitHandler(prompt);
      }
      if (method === "prompt.status") {
        return statusHandler(params as { session_id: string; client_message_id: string });
      }
      throw new Error(`Unexpected request: ${method}`);
    },
    async once(method: string) {
      if (method === "session.create") {
        return { session_id: "s-created", epoch: "e1" };
      }
      if (method === "session.interrupt") {
        return { ok: true };
      }
      throw new Error(`Unexpected once: ${method}`);
    },
    command: async <T>(_name: string, _params: unknown, run: (key: RequestKey) => Promise<T>) =>
      run(new RequestKey(crypto.randomUUID())),
  };
  return client;
}

const flushMicrotasks = async (turns = 6) => {
  for (let i = 0; i < turns; i += 1) {
    await new Promise((resolve) => setTimeout(resolve, 15));
  }
};

function deferredSubmit() {
  let reject: (error: Error) => void = () => undefined;
  const promise = new Promise<{ message_id: number }>((_resolve, onReject) => {
    reject = onReject;
  });
  return { promise, reject: (error: Error) => reject(error) };
}

describe("createOfflineQueue", () => {
  it("keeps FIFO order per session, deduplicates by retryKey, and persists text-only entries", () => {
    const storage = memoryStorage();
    const queue = createOfflineQueue({ storage });
    const file = new File(["hello"], "notes.txt", { type: "text/plain" });

    queue.enqueue({
      localId: "m1",
      retryKey: "k1",
      sessionId: "s1",
      text: "First offline message",
      files: [],
      rawFiles: [file],
      card: null,
      queuedAt: 100,
    });
    queue.enqueue({
      localId: "m1-dup",
      retryKey: "k1",
      sessionId: "s1",
      text: "Duplicate ignored",
      files: [],
      rawFiles: [],
      card: null,
      queuedAt: 101,
    });
    queue.enqueue({
      localId: "m2",
      retryKey: "k2",
      sessionId: "s1",
      text: "Second offline message",
      files: [],
      rawFiles: [],
      card: null,
      queuedAt: 200,
    });
    queue.enqueue({
      localId: "m3",
      retryKey: "k3",
      sessionId: "s2",
      text: "Other session message",
      files: [],
      rawFiles: [],
      card: null,
      queuedAt: 300,
    });

    expect(queue.list("s1").map((item) => item.text)).toEqual([
      "First offline message",
      "Second offline message",
    ]);
    expect(queue.list("s1")[0]?.rawFiles).toEqual([file]);
    expect(queue.size("s1")).toBe(2);
    expect(queue.size()).toBe(3);

    const reloaded = createOfflineQueue({ storage });
    expect(reloaded.list("s1").map((item) => [item.retryKey, item.text, item.rawFiles])).toEqual([
      ["k1", "First offline message", []],
      ["k2", "Second offline message", []],
    ]);
    expect(reloaded.list("s2").map((item) => item.text)).toEqual(["Other session message"]);
  });

  it("handles missing storage, quota errors, and corrupt JSON without throwing", () => {
    const failingStorage: QueueStorage = {
      getItem: () => "{not-json",
      setItem: () => {
        throw new Error("QuotaExceededError");
      },
      removeItem: () => {
        throw new Error("SecurityError");
      },
    };
    const queue = createOfflineQueue({ storage: failingStorage });
    expect(queue.size()).toBe(0);
    expect(() =>
      queue.enqueue({
        localId: "m1",
        retryKey: "k1",
        sessionId: "s1",
        text: "Still works in memory",
        files: [],
        rawFiles: [],
        card: null,
      }),
    ).not.toThrow();
    expect(queue.peek("s1")?.text).toBe("Still works in memory");

    const memoryOnly = createOfflineQueue({ storage: null });
    memoryOnly.enqueue({
      localId: "m2",
      retryKey: "k2",
      sessionId: null,
      text: "Fresh chat prompt",
      files: [],
      rawFiles: [],
      card: null,
    });
    memoryOnly.retarget(null, "s-new");
    expect(memoryOnly.list(null)).toEqual([]);
    expect(memoryOnly.list("s-new").map((item) => item.text)).toEqual(["Fresh chat prompt"]);
  });
});

describe("chat offline send queue and delivery reliability", () => {
  it("queues messages while offline and flushes them in FIFO order on reconnect with preserved clientNonce", async () => {
    const fake = createFakeClient("open");
    const offlineQueue = createOfflineQueue({ storage: memoryStorage() });
    const chat = createChat(fake as unknown as EngineClient, {
      offlineQueue,
      retryDelaysMs: [5, 10],
    });
    const stop = chat.$chat.listen(() => undefined);

    try {
      chat.open("s1");
      await flushMicrotasks();

      fake.setState("reconnecting");
      expect(chat.send("First offline")).toBe(true);
      expect(chat.send("Second offline")).toBe(true);

      const queued = chat.$chat.get().messages;
      expect(queued).toHaveLength(2);
      expect(queued[0]?.role === "rep" && queued[0].delivery).toEqual({ state: "queued" });
      expect(queued[1]?.role === "rep" && queued[1].delivery).toEqual({ state: "queued" });
      const firstKey = queued[0]?.role === "rep" ? queued[0].retryKey : undefined;
      const secondKey = queued[1]?.role === "rep" ? queued[1].retryKey : undefined;
      expect(firstKey).toBeTruthy();
      expect(secondKey).toBeTruthy();
      expect(firstKey).not.toBe(secondKey);
      expect(fake.submitted).toHaveLength(0);

      fake.setState("open");
      await flushMicrotasks();

      expect(fake.submitted.map((item) => [item.text, item.client_message_id])).toEqual([
        ["First offline", firstKey],
        ["Second offline", secondKey],
      ]);
      const delivered = chat.$chat.get().messages.filter((item) => item.role === "rep");
      expect(delivered.map((item) => [item.text, item.messageId, item.delivery])).toEqual([
        ["First offline", 1, undefined],
        ["Second offline", 2, undefined],
      ]);
      expect(offlineQueue.size("s1")).toBe(0);
    } finally {
      stop();
    }
  });

  it("auto-retries transient transport errors up to 2 times and clears delivery state once sent", async () => {
    const fake = createFakeClient("open");
    const offlineQueue = createOfflineQueue({ storage: memoryStorage() });
    const chat = createChat(fake as unknown as EngineClient, {
      offlineQueue,
      retryDelaysMs: [10, 10],
    });
    const observedDeliveries: unknown[] = [];
    const stop = chat.$chat.listen((state) => {
      const userMsg = state.messages.find((item) => item.role === "rep");
      if (userMsg?.role === "rep" && userMsg.delivery) observedDeliveries.push(userMsg.delivery);
    });

    try {
      chat.open("s1");
      await flushMicrotasks();

      let calls = 0;
      fake.setSubmitHandler(async () => {
        calls += 1;
        if (calls <= 2) throw new Error("Transient socket drop");
        return { message_id: 42 };
      });

      expect(chat.send("Check quarterly numbers")).toBe(true);
      await flushMicrotasks(8);

      expect(calls).toBe(3);
      expect(new Set(fake.submitted.map((item) => item.client_message_id)).size).toBe(1);
      expect(observedDeliveries).toEqual([
        { state: "retrying", attempt: 1 },
        { state: "retrying", attempt: 2 },
      ]);
      const userMsg = chat.$chat.get().messages.find((item) => item.role === "rep");
      expect(userMsg?.role === "rep" && userMsg.messageId).toBe(42);
      expect(userMsg?.role === "rep" && userMsg.delivery).toBeUndefined();
    } finally {
      stop();
    }
  });

  it("leaves a transiently failed send queued when the connection drops offline, then flushes on reconnect", async () => {
    const fake = createFakeClient("open");
    const offlineQueue = createOfflineQueue({ storage: memoryStorage() });
    const chat = createChat(fake as unknown as EngineClient, {
      offlineQueue,
      retryDelaysMs: [10, 10],
    });
    const stop = chat.$chat.listen(() => undefined);

    try {
      chat.open("s1");
      await flushMicrotasks();

      let firstCall = true;
      fake.setSubmitHandler(async () => {
        if (firstCall) {
          firstCall = false;
          fake.setState("reconnecting");
          throw new Error("Socket dropped");
        }
        return { message_id: 77 };
      });

      expect(chat.send("Survive disconnect")).toBe(true);
      await flushMicrotasks();

      const pending = chat.$chat.get().messages.find((item) => item.role === "rep");
      expect(pending?.role === "rep" && pending.delivery).toEqual({ state: "queued" });
      expect(offlineQueue.size("s1")).toBe(1);

      fake.setState("open");
      await flushMicrotasks();

      const sent = chat.$chat.get().messages.find((item) => item.role === "rep");
      expect(sent?.role === "rep" && sent.messageId).toBe(77);
      expect(sent?.role === "rep" && sent.delivery).toBeUndefined();
      expect(fake.submitted).toHaveLength(2);
      expect(fake.submitted[0]?.client_message_id).toBe(fake.submitted[1]?.client_message_id);
    } finally {
      stop();
    }
  });

  it("marks permanent validation refusals as failed without retrying and supports manual resend and delete", async () => {
    const fake = createFakeClient("open");
    const offlineQueue = createOfflineQueue({ storage: memoryStorage() });
    const chat = createChat(fake as unknown as EngineClient, {
      offlineQueue,
      retryDelaysMs: [5, 5],
    });
    const stop = chat.$chat.listen(() => undefined);

    try {
      chat.open("s1");
      await flushMicrotasks();

      let refuse = true;
      fake.setSubmitHandler(async () => {
        if (refuse) throw new EngineError(RPC_ERROR_CODES.INVALID_PARAMS, "Prompt is invalid.");
        return { message_id: 99 };
      });

      expect(chat.send("Bad prompt first")).toBe(true);
      await flushMicrotasks();

      expect(fake.submitted).toHaveLength(1);
      const failed = chat.$chat.get().messages.find((item) => item.role === "rep");
      expect(failed?.role).toBe("rep");
      if (failed?.role !== "rep") throw new Error("expected user message");
      expect(failed.messageId).toBeNull();
      expect(failed.delivery?.state).toBe("failed");
      if (failed.delivery?.state === "failed") {
        expect(failed.delivery.error).toContain("Prompt is invalid.");
      }

      const originalKey = failed.retryKey;
      refuse = false;
      expect(chat.resendMessage(failed.id)).toBe(true);
      await flushMicrotasks();

      expect(fake.submitted).toHaveLength(2);
      expect(fake.submitted[1]?.client_message_id).toBe(originalKey);
      const resent = chat.$chat.get().messages.find((item) => item.id === failed.id);
      expect(resent?.role === "rep" && resent.messageId).toBe(99);
      expect(resent?.role === "rep" && resent.delivery).toBeUndefined();
    } finally {
      stop();
    }
  });

  it("marks a send failed after exhausting transient retries and lets the user delete unsent messages", async () => {
    const fake = createFakeClient("open");
    const offlineQueue = createOfflineQueue({ storage: memoryStorage() });
    const chat = createChat(fake as unknown as EngineClient, {
      offlineQueue,
      retryDelaysMs: [5, 5],
    });
    const stop = chat.$chat.listen(() => undefined);

    try {
      chat.open("s1");
      await flushMicrotasks();

      fake.setSubmitHandler(async () => {
        throw new Error("Request timeout while sending");
      });

      expect(chat.send("Will exhaust retries")).toBe(true);
      await flushMicrotasks(8);

      expect(fake.submitted).toHaveLength(3);
      const failed = chat.$chat.get().messages.find((item) => item.role === "rep");
      expect(failed?.role === "rep" && failed.delivery?.state).toBe("failed");

      expect(failed && chat.deleteUnsentMessage(failed.id)).toBe(true);
      expect(chat.$chat.get().messages).toEqual([]);

      fake.setState("reconnecting");
      expect(chat.send("Discard before reconnect")).toBe(true);
      const queued = chat.$chat.get().messages.find((item) => item.role === "rep");
      expect(queued?.role === "rep" && queued.delivery).toEqual({ state: "queued" });
      expect(offlineQueue.size("s1")).toBe(1);

      expect(queued && chat.deleteUnsentMessage(queued.id)).toBe(true);
      expect(chat.$chat.get().messages).toEqual([]);
      expect(offlineQueue.size("s1")).toBe(0);

      const submitSpy = vi.fn(async () => ({ message_id: 200 }));
      fake.setSubmitHandler(submitSpy);
      fake.setState("open");
      await flushMicrotasks();
      expect(submitSpy).not.toHaveBeenCalled();
    } finally {
      stop();
    }
  });

  it("does not re-queue a deleted message when the socket drops mid-flight", async () => {
    const fake = createFakeClient("reconnecting");
    const offlineQueue = createOfflineQueue({ storage: memoryStorage() });
    const chat = createChat(fake as unknown as EngineClient, {
      offlineQueue,
      retryDelaysMs: [5],
    });
    const stop = chat.$chat.listen(() => undefined);

    try {
      chat.open("s1");
      await flushMicrotasks();

      expect(chat.send("Cancel while flushing")).toBe(true);
      const queued = chat.$chat.get().messages[0];
      expect(queued).toBeDefined();
      if (!queued) throw new Error("expected queued user message");

      const pendingSubmit = deferredSubmit();
      fake.setSubmitHandler(() => pendingSubmit.promise);

      fake.setState("open");
      await flushMicrotasks();
      expect(fake.submitted).toHaveLength(1);

      expect(chat.deleteUnsentMessage(queued.id)).toBe(true);
      fake.setState("reconnecting");
      pendingSubmit.reject(new Error("socket closed"));
      await flushMicrotasks();

      expect(offlineQueue.size("s1")).toBe(0);
      expect(chat.$chat.get().messages).toEqual([]);
      expect(chat.$turns.get().get("s1")?.asked).toBeNull();

      const submitSpy = vi.fn(async () => ({ message_id: 300 }));
      fake.setSubmitHandler(submitSpy);
      fake.setState("open");
      await flushMicrotasks();
      expect(submitSpy).not.toHaveBeenCalled();
    } finally {
      stop();
    }
  });

  it("clears the empty streaming reply and session turn when a deleted send fails permanently", async () => {
    const fake = createFakeClient("open");
    const offlineQueue = createOfflineQueue({ storage: memoryStorage() });
    const chat = createChat(fake as unknown as EngineClient, {
      offlineQueue,
      retryDelaysMs: [5],
    });
    const stop = chat.$chat.listen(() => undefined);

    try {
      chat.open("s1");
      await flushMicrotasks();

      const pendingSubmit = deferredSubmit();
      fake.setSubmitHandler(() => pendingSubmit.promise);

      expect(chat.send("Cancel before refusal")).toBe(true);
      const pending = chat.$chat.get().messages[0];
      expect(pending).toBeDefined();
      if (!pending) throw new Error("expected user message");

      await flushMicrotasks(1);
      expect(fake.submitted).toHaveLength(1);

      expect(chat.deleteUnsentMessage(pending.id)).toBe(true);
      pendingSubmit.reject(new EngineError(RPC_ERROR_CODES.INVALID_PARAMS, "Rejected"));
      await flushMicrotasks();

      expect(chat.$chat.get().messages).toEqual([]);
      expect(chat.$turns.get().get("s1")?.asked).toBeNull();

      fake.setSubmitHandler(async () => ({ message_id: 301 }));
      expect(chat.send("Follow-up works")).toBe(true);
    } finally {
      stop();
    }
  });

  it("clears the empty streaming reply when a direct send is deleted during retry backoff", async () => {
    const fake = createFakeClient("open");
    const offlineQueue = createOfflineQueue({ storage: memoryStorage() });
    const chat = createChat(fake as unknown as EngineClient, {
      offlineQueue,
      retryDelaysMs: [80],
    });
    const stop = chat.$chat.listen(() => undefined);

    try {
      chat.open("s1");
      await flushMicrotasks();

      fake.setSubmitHandler(async () => {
        throw new Error("Request timeout while sending");
      });

      expect(chat.send("Cancel during retry")).toBe(true);
      const pending = chat.$chat.get().messages[0];
      expect(pending).toBeDefined();
      if (!pending) throw new Error("expected user message");

      await flushMicrotasks(1);
      const retrying = chat.$chat.get().messages[0];
      expect(retrying && retrying.role !== "atlas" && retrying.delivery?.state).toBe("retrying");

      expect(chat.deleteUnsentMessage(pending.id)).toBe(true);
      await new Promise((resolve) => setTimeout(resolve, 110));
      await flushMicrotasks(1);

      expect(chat.$chat.get().messages).toEqual([]);
      expect(chat.$turns.get().get("s1")?.asked).toBeNull();

      fake.setSubmitHandler(async () => ({ message_id: 302 }));
      expect(chat.send("Can send again")).toBe(true);
    } finally {
      stop();
    }
  });
});
