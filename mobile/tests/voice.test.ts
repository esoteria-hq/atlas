import { test } from "node:test";
import assert from "node:assert/strict";
import { listen } from "../src/voice";
function setup() {
  const frames: unknown[] = [];
  let text = "",
    error = "";
  const socket = {
    send(frame: unknown) {
      frames.push(typeof frame === "string" ? JSON.parse(frame) : frame);
    },
    close() {},
    onopen() {},
    onmessage(_e: MessageEvent) {},
    onclose() {},
  };
  const handle = listen(socket, "id", {
    ready() {},
    text: (value) => (text = value),
    fail: (reason) => (error = reason),
  });
  socket.onopen();
  function reply(id: string) {
    socket.onmessage(
      new MessageEvent("message", {
        data: JSON.stringify({
          type: "transcript.final",
          take_id: id,
          text: "hello",
        }),
      }),
    );
  }
  return { handle, socket, frames, reply, result: () => ({ text, error }) };
}
test("only confirm the stopped take and ignore late close", () => {
  const { handle, frames, reply, socket, result } = setup();
  const buffer = new ArrayBuffer(16);
  handle.audio(buffer);
  handle.finish();
  handle.finish();
  handle.audio(buffer);
  assert.deepEqual(frames, [
    { type: "start", take_id: "id", app: "Atlas" },
    buffer,
    { type: "stop" },
  ]);
  reply("other");
  assert.equal(result().text, "");
  reply("id");
  socket.onclose();
  assert.deepEqual(result(), { text: "hello", error: "" });
});
test("cancel drops a late transcript and close fails an active take", () => {
  const { handle, frames, reply, result } = setup();
  handle.cancel();
  reply("id");
  assert.deepEqual(frames.at(-1), { type: "cancel" });
  assert.deepEqual(result(), { text: "", error: "" });
  const second = setup();
  second.socket.onclose();
  assert.ok(second.result().error);
});
