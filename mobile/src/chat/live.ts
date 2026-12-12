import type {
  HistoryPart,
  SessionEvent,
  SessionResumeResult,
} from "../../../desktop/src/contract/generated";

export function resumeReply(snapshot: SessionResumeResult) {
  return {
    seq: snapshot.latest_seq,
    running: snapshot.running,
    line: snapshot.status_line ?? snapshot.inflight?.status_line ?? null,
    parts: snapshot.inflight?.parts ?? [],
    streaming: {} as Record<string, string>,
    error: null as string | null,
  };
}
type Reply = ReturnType<typeof resumeReply>;

export function liveReply(previous: Reply, event: SessionEvent): Reply {
  if (event.seq <= previous.seq) return previous;
  const state = { ...previous, seq: event.seq };
  const append = (part: HistoryPart) => ({
    ...state,
    parts: [...state.parts, part],
  });
  switch (event.type) {
    case "message.sent_delta": {
      const { tool_call_id: id, text } = event.payload;
      return {
        ...state,
        running: true,
        streaming: {
          ...state.streaming,
          [id]: (state.streaming[id] ?? "") + text,
        },
      };
    }
    case "message.sent_retract":
    case "message.sent": {
      state.streaming = { ...state.streaming };
      if (event.payload.tool_call_id)
        delete state.streaming[event.payload.tool_call_id];
      return event.type === "message.sent"
        ? append({ kind: "message", ...event.payload })
        : state;
    }
    case "message.correction":
      return append({ kind: "correction", ...event.payload });
    case "info_cards.shown":
      return append({ kind: "info_cards", ...event.payload });
    case "approval.request":
    case "approval.update": {
      const { card } = event.payload;
      const parts = state.parts.filter(
        (p) => p.kind !== "approval" || p.card.id !== card.id,
      );
      if (
        event.type === "approval.request" ||
        parts.length < state.parts.length
      )
        return { ...state, parts: [...parts, { kind: "approval", card }] };
      return state;
    }
    case "status_line.set":
      return { ...state, running: true, line: event.payload.text };
    case "status_line.cleared":
      return { ...state, line: null };
    case "message.complete":
      return {
        ...state,
        running: false,
        parts: [],
        streaming: {},
        line: null,
        error:
          event.payload.status === "error"
            ? event.payload.error || "Atlas couldn’t finish this reply."
            : null,
      };
    default:
      return state;
  }
}
