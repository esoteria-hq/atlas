import Module from "node:module";
import { EventEmitter } from "node:events";
import { setImmediate as tick } from "node:timers/promises";
import { test } from "node:test";
import assert from "node:assert/strict";
import { listen } from "../src/voice";
function voiceSocket() {
  const frames: unknown[] = [];
  return {
    frames,
    closed: false,
    send(frame: unknown) {
      frames.push(typeof frame === "string" ? JSON.parse(frame) : frame);
    },
    close() {
      this.closed = true;
    },
    onopen() {},
    onmessage(_e: MessageEvent) {},
    onclose() {},
  };
}
function setup() {
  const socket = voiceSocket();
  let text = "",
    error = "";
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
  return {
    handle,
    socket,
    frames: socket.frames,
    reply,
    result: () => ({ text, error }),
  };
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

test("leaving a mounted composer cancels dictation, including pending starts", async (t) => {
  const navigation = Object.assign(new EventEmitter(), {
    isFocused: () => true,
  });
  const app = new EventEmitter();
  let buffer!: (frame: { data: ArrayBuffer }) => void;
  let start = Promise.resolve();
  const stream = {
    isStreaming: false,
    async start() {
      await start;
      stream.isStreaming = true;
    },
    stop() {
      stream.isStreaming = false;
    },
  };
  let socket!: ReturnType<typeof voiceSocket>;
  t.mock.method(globalThis, "WebSocket", function () {
    socket = voiceSocket();
    return socket;
  });
  const modules: Record<string, unknown> = {
    react: {
      ...require("react"),
      useRef: (current: unknown) => ({ current }),
      useState: (value: string) => [value, () => {}],
      useCallback: (callback: () => unknown) => callback,
      useEffect: (effect: () => unknown) => effect(),
    },
    "react-native": {
      Platform: { OS: "ios" },
      Pressable: "button",
      AppState: {
        addEventListener(name: string, handler: () => void) {
          app.on(name, handler);
          return { remove: () => app.off(name, handler) };
        },
      },
    },
    "expo-audio": {
      requestRecordingPermissionsAsync: async () => ({ granted: true }),
      setAudioModeAsync: async () => {},
      useAudioStream({ onBuffer }: { onBuffer: typeof buffer }) {
        buffer = onBuffer;
        return { stream };
      },
    },
    "expo-crypto": { randomUUID: () => "id" },
    "lucide-react-native": { Mic: "mic" },
    "./runtime": {
      useAtlas: () => ({
        online: true,
        profile: { serverUrl: "https://atlas.test" },
      }),
    },
    "./theme": { useColors: () => ({}) },
    "./ui": {},
    "./brand": {},
    "./link/useLoadedNavigation": { useOptionalNavigation: () => navigation },
    "./useNavigation": {
      useNavigation: () => navigation,
    },
  };
  const load = Module.prototype.require;
  t.mock.method(
    Module.prototype,
    "require",
    function (this: Module, id: string) {
      return modules[id] ?? load.call(this, id);
    },
  );
  modules["expo-router"] = require("expo-router/build/useFocusEffect");
  const { Dictate } = require("../src/audio") as typeof import("../src/audio");
  const button = Dictate({ onText: assert.fail });
  const press = button.props.onPress;
  await press();
  const first = socket;
  first.onopen();
  await tick();
  assert.ok(stream.isStreaming);
  const sample = { data: new ArrayBuffer(16) };
  buffer(sample);
  assert.equal(first.frames.at(-1), sample.data);
  navigation.emit("blur");
  buffer(sample);
  assert.deepEqual(first.frames.at(-1), { type: "cancel" });
  assert.ok(first.closed);
  assert.equal(stream.isStreaming, false);

  navigation.emit("focus");
  const opening = press();
  navigation.emit("blur");
  await opening;
  assert.equal(socket, first);

  navigation.emit("focus");
  const pending = Promise.withResolvers<void>();
  start = pending.promise;
  await press();
  socket.onopen();
  await tick();
  navigation.emit("blur");
  pending.resolve();
  await tick();
  assert.equal(stream.isStreaming, false);
  assert.ok(socket.closed);

  navigation.emit("focus");
  await press();
  socket.onopen();
  await tick();
  assert.ok(stream.isStreaming);
  app.emit("change", "background");
  assert.ok(socket.closed);
  assert.equal(stream.isStreaming, false);
});
