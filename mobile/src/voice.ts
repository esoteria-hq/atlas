import {
  FINAL_TEXT_WITHIN_MS,
  type DictateFrame,
} from "../../desktop/src/contract/generated";
import { isRecord, readJson } from "../../desktop/src/shared/narrow";

type Events = {
  ready: () => void;
  text: (value: string) => void;
  fail: (reason: string) => void;
};
type Socket = Pick<
  WebSocket,
  "send" | "close" | "onopen" | "onmessage" | "onclose"
>;
export function listen(socket: Socket, id: string, events: Events) {
  let state: "connecting" | "listening" | "waiting" | "done" = "connecting";
  const send = (frame: DictateFrame) => socket.send(JSON.stringify(frame));
  const close = () => {
    state = "done";
    clearTimeout(deadline);
    socket.close();
  };
  const fail = (
    reason = "Atlas couldn’t hear you. Check your connection and try again.",
  ) => {
    if (state === "done") return;
    close();
    events.fail(reason);
  };
  let deadline = setTimeout(fail, 15000);
  socket.onclose = () => fail();
  socket.onopen = () => {
    if (state !== "connecting") return;
    clearTimeout(deadline);
    state = "listening";
    send({ type: "start", take_id: id, app: "Atlas" });
    events.ready();
  };
  socket.onmessage = ({ data }) => {
    if (state === "done" || typeof data !== "string") return;
    const reply = readJson(data);
    if (!isRecord(reply)) return;
    if (reply.type === "error")
      return fail(
        reply.code === "stt_preparing"
          ? "Atlas is preparing speech recognition. Try again shortly."
          : "Speech recognition is unavailable. Check Speech in Atlas settings.",
      );
    if (state !== "waiting") return;
    if (reply.type === "transcript.partial") {
      clearTimeout(deadline);
      deadline = setTimeout(fail, FINAL_TEXT_WITHIN_MS);
    }
    if (
      reply.type === "transcript.final" &&
      reply.take_id === id &&
      typeof reply.text === "string"
    ) {
      if (!reply.text.trim()) return fail("No words heard. Try again.");
      close();
      events.text(reply.text);
    }
  };
  return {
    audio: (data: ArrayBuffer) => {
      if (state === "listening") socket.send(data);
    },
    finish: () => {
      if (state !== "listening") return;
      state = "waiting";
      deadline = setTimeout(fail, FINAL_TEXT_WITHIN_MS);
      send({ type: "stop" });
    },
    cancel: () => {
      if (state === "done") return;
      if (state !== "connecting") send({ type: "cancel" });
      close();
    },
  };
}
