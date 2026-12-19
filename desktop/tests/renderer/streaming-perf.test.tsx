// Streaming performance contracts: frame-batched delta coalescing, fast-path job-card dedupe,
// and flicker-free throttled Shiki highlighting.
import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  EventPayloads,
  EventType,
  RunUsage,
  SessionEvent,
} from "../../src/contract/generated";
import { Markdown } from "../../src/renderer/components/markdown";
import { MarkdownCodeBlock } from "../../src/renderer/components/markdown-code";
import * as codeColours from "../../src/renderer/lib/code-colours";
import { runEventListener } from "../../src/renderer/store/chat-run-events";
import {
  createTranscript,
  jobCardsUnderLatest,
  type Reply,
  type TranscriptMessage,
} from "../../src/renderer/store/chat-transcript";
import { setTheme } from "../../src/renderer/store/theme";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const NO_USAGE: RunUsage = {
  input_tokens: 0,
  cached_tokens: 0,
  cache_write_tokens: 0,
  output_tokens: 0,
  reasoning_tokens: 0,
  cost_usd: 0,
};

const sessionEvent = <T extends EventType>(
  type: T,
  payload: EventPayloads[T],
  sessionId = "s-stream",
): SessionEvent => ({ type, session_id: sessionId, seq: 1, payload }) as SessionEvent;

function startStreamingTranscript(sessionId = "s-stream") {
  const transcript = createTranscript("open");
  transcript.update(() => ({
    sessionId,
    messages: [transcript.newRepMessage("Write a parser"), transcript.newReply()],
  }));
  const onEvent = runEventListener(transcript, {
    showsRun: () => true,
    readAgain: () => undefined,
  });
  return { transcript, onEvent };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  setTheme("light");
});

describe("frame-batched chat delta coalescing", () => {
  it("coalesces 500 rapid message.delta events into one store update on nextFrame", () => {
    vi.useFakeTimers();
    const { transcript, onEvent } = startStreamingTranscript();
    let notifications = 0;
    const stop = transcript.$chat.listen(() => {
      notifications += 1;
    });

    const expected: string[] = [];
    for (let i = 0; i < 500; i += 1) {
      const chunk = `tok${i} `;
      expected.push(chunk);
      onEvent(sessionEvent("message.delta", { text: chunk }));
    }

    expect(notifications).toBe(0);

    vi.advanceTimersByTime(20);

    expect(notifications).toBe(1);
    const reply = transcript.$chat.get().messages.at(-1) as Reply;
    expect(reply.parts).toEqual([{ kind: "text", text: expected.join("") }]);
    stop();
    onEvent.cancel();
  });

  it("flushes buffered deltas synchronously before message.complete, tool.start, and message.retract", () => {
    vi.useFakeTimers();
    const { transcript, onEvent } = startStreamingTranscript();
    let notifications = 0;
    const stop = transcript.$chat.listen(() => {
      notifications += 1;
    });

    for (let i = 0; i < 50; i += 1) {
      onEvent(sessionEvent("message.delta", { text: `a${i}` }));
    }
    onEvent(sessionEvent("message.retract", { text: "a49" }));
    onEvent(
      sessionEvent("tool.start", {
        tool_call_id: "c1",
        name: "Read",
        arguments: {},
        doing: "Reading",
        did: "Read",
        at: 1,
      }),
    );
    for (let i = 0; i < 50; i += 1) {
      onEvent(sessionEvent("message.delta", { text: `b${i}` }));
    }
    onEvent(
      sessionEvent("message.complete", {
        status: "complete",
        text: "",
        error: null,
        usage: NO_USAGE,
      }),
    );

    const reply = transcript.$chat.get().messages.at(-1) as Reply;
    expect(reply.status).toBe("complete");
    expect(reply.parts[0]).toEqual({
      kind: "text",
      text: Array.from({ length: 49 }, (_, i) => `a${i}`).join(""),
    });
    expect(reply.parts[1]).toMatchObject({ kind: "tool", callId: "c1" });
    expect(reply.parts[2]).toEqual({
      kind: "text",
      text: Array.from({ length: 50 }, (_, i) => `b${i}`).join(""),
    });
    // Far fewer store updates than the 100 individual delta events.
    expect(notifications).toBeLessThan(10);
    stop();
    onEvent.cancel();
  });

  it("coalesces rapid message.sent_delta events per frame and replaces cleanly on message.sent", () => {
    vi.useFakeTimers();
    const { transcript, onEvent } = startStreamingTranscript();
    let notifications = 0;
    const stop = transcript.$chat.listen(() => {
      notifications += 1;
    });

    for (let i = 0; i < 100; i += 1) {
      onEvent(sessionEvent("message.sent_delta", { tool_call_id: "send-1", text: `w${i} ` }));
    }
    expect(notifications).toBe(0);

    vi.advanceTimersByTime(20);
    expect(notifications).toBe(1);
    const streamingReply = transcript.$chat.get().messages.at(-1) as Reply;
    expect(streamingReply.parts).toMatchObject([
      {
        kind: "message",
        callId: "send-1",
        streaming: true,
        content: Array.from({ length: 100 }, (_, i) => `w${i} `).join(""),
      },
    ]);

    onEvent(sessionEvent("message.sent_delta", { tool_call_id: "send-1", text: "tail" }));
    onEvent(
      sessionEvent("message.sent", {
        tool_call_id: "send-1",
        type: "text",
        content: "Final message.",
        images: [],
        attachment: null,
        voice_memo: false,
      }),
    );
    const finalizedReply = transcript.$chat.get().messages.at(-1) as Reply;
    expect(finalizedReply.parts).toMatchObject([
      { kind: "message", callId: "send-1", content: "Final message." },
    ]);
    stop();
    onEvent.cancel();
  });
});

describe("jobCardsUnderLatest fast path", () => {
  it("returns the original transcript array when no duplicate coding jobs exist and deduplicates when they do", () => {
    const transcript = createTranscript("open");
    const plain: TranscriptMessage[] = [
      transcript.newRepMessage("Hello"),
      {
        ...transcript.newReply(),
        status: "complete",
        parts: [{ kind: "text", text: "Hi there" }],
      },
    ];
    expect(jobCardsUnderLatest(plain)).toBe(plain);

    const withDupes: TranscriptMessage[] = [
      {
        ...transcript.newReply(),
        status: "complete",
        parts: [
          {
            kind: "message",
            callId: "s1",
            type: "text",
            content: "Started job",
            images: [],
            attachment: null,
            voiceMemo: false,
            codingJobs: ["job-1", "job-2"],
          },
        ],
      },
      {
        ...transcript.newReply(),
        status: "complete",
        parts: [
          {
            kind: "message",
            callId: "s2",
            type: "text",
            content: "Updated job",
            images: [],
            attachment: null,
            voiceMemo: false,
            codingJobs: ["job-1"],
          },
        ],
      },
    ];
    const deduped = jobCardsUnderLatest(withDupes);
    expect(deduped).not.toBe(withDupes);
    expect((deduped[0] as Reply).parts[0]).toMatchObject({ codingJobs: ["job-2"] });
    expect((deduped[1] as Reply).parts[0]).toMatchObject({ codingJobs: ["job-1"] });
    expect(jobCardsUnderLatest(withDupes)).toBe(deduped);
  });
});

describe("FencedCodeBlock streaming highlight behavior", () => {
  it("keeps prior highlighted spans without flashing to plain text and throttles Shiki calls", async () => {
    // Warm up the shared Shiki highlighter before installing fake timers.
    await codeColours.colourLines("const warmup = 0;", "ts", "light");
    const spy = vi.spyOn(codeColours, "colourLines");
    vi.useFakeTimers();

    const base = "const uniqueStreamingAlpha = 1;\n";
    const { container, rerender } = render(
      <MarkdownCodeBlock>
        <code className="language-ts">{base}</code>
      </MarkdownCodeBlock>,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    const initialKeyword = screen.getByText("const");
    expect(initialKeyword.tagName).toBe("SPAN");
    expect(spy).toHaveBeenCalledTimes(1);

    let accumulated = base;
    for (let i = 1; i <= 30; i += 1) {
      accumulated += `const step${i} = ${i};\n`;
      rerender(
        <MarkdownCodeBlock>
          <code className="language-ts">{accumulated}</code>
        </MarkdownCodeBlock>,
      );
      // Prior highlighted tokens must stay rendered as colored spans (no flash to plain text),
      // while the full accumulated text stays immediately visible in <pre>.
      const spans = container.querySelectorAll("pre code span");
      expect(spans.length).toBeGreaterThan(0);
      expect(container.querySelector("pre")?.textContent).toBe(accumulated);
    }

    // All 30 rapid updates inside the throttle window must not invoke Shiki per token.
    expect(spy).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
    });

    // Trailing highlight runs once with the exact final text.
    expect(spy).toHaveBeenCalledTimes(2);
    expect(spy.mock.calls[1]?.[0]).toBe(accumulated);
    expect(container.querySelector("pre")?.textContent).toBe(accumulated);
    expect(container.querySelectorAll("pre code span").length).toBeGreaterThan(30);
  }, 15_000);

  it("skips LRU cache writes for transient streaming prefixes and caches the settled final block", async () => {
    await codeColours.colourLines("const warmupCache = 0;", "ts", "light");

    const prefix = "const uniqueTransientPrefix991 = 1;\n";
    const finalCode = `${prefix}const uniqueSettledFinal991 = 2;\n`;

    const { rerender } = render(<Markdown text={`\`\`\`ts\n${prefix}\`\`\``} streaming />);

    await waitFor(() => {
      expect(screen.getByText("const").tagName).toBe("SPAN");
    });
    expect(codeColours.peekColourLines(prefix, "typescript", "light")).toBeUndefined();

    rerender(<Markdown text={`\`\`\`ts\n${finalCode}\`\`\``} streaming={false} />);

    await waitFor(() => {
      expect(codeColours.peekColourLines(finalCode, "typescript", "light")).toBeDefined();
    });
    expect(codeColours.peekColourLines(prefix, "typescript", "light")).toBeUndefined();
  }, 15_000);
});

describe("SessionMessages streaming layout behavior", () => {
  it("avoids per-token querySelectorAll/getBoundingClientRect layout reflows during streaming deltas", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Stream a long reply{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("Initial chunk. "));

    const log = sessionLog();
    const querySpy = vi.spyOn(log, "querySelectorAll");
    const rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");

    for (let i = 0; i < 20; i += 1) {
      await engineDoes(() => run.delta(`word${i} `));
    }

    expect(querySpy).not.toHaveBeenCalled();
    expect(rectSpy).not.toHaveBeenCalled();
    expect(log).toHaveTextContent("Initial chunk. word0 word1");
  });
});
