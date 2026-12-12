import { test } from "node:test";
import assert from "node:assert/strict";
import {
  memoPlayer,
  stopMemo,
  type Tick,
  type MemoState,
} from "../src/chat/memo-player";

const audio = { data: "SUQz", media_type: "audio/mpeg" };
const segments = async () => ({
  segments: ["first", "second"],
  truncated: true,
});
const next = () => new Promise((resolve) => setImmediate(resolve));
function rig(load = async (_i: number) => audio, read = segments) {
  const calls: string[] = [];
  let tick!: (s: Tick) => void;
  let state!: MemoState;
  const player = memoPlayer(
    {
      segments: read,
      audio: load,
      clip: () => ({
        listen(cb) {
          tick = cb;
        },
        play() {
          calls.push("play");
        },
        pause() {
          calls.push("pause");
        },
        seek: async (time) => {
          calls.push(String(time));
        },
        dispose() {
          calls.push("dispose");
        },
      }),
    },
    (s) => {
      state = s;
    },
  );
  return { player, calls, tick: () => tick, state: () => state };
}
const playing = {
  currentTime: 3,
  duration: 20,
  playing: true,
  didJustFinish: false,
  error: null,
};
test("cancel while fetching the transcript prevents any speech request", async () => {
  const log: number[] = [];
  const { player, calls } = rig(async (i) => {
    log.push(i);
    return audio;
  });
  player.toggle();
  player.stop();
  await next();
  assert.deepEqual(log, []);
  assert.deepEqual(calls, []);
});
test("a late audio reply cannot restart after cancellation or navigation", async () => {
  let finish!: () => void;
  const wait = new Promise<void>((r) => {
    finish = r;
  });
  const { player, calls, state } = rig(async () => {
    await wait;
    return audio;
  });
  player.toggle();
  await next();
  assert.equal(state().phase, "preparing");
  player.stop();
  finish();
  await next();
  assert.deepEqual(calls, []);
  assert.equal(state().phase, "idle");
});
test("each part plays on demand; late completion cannot double-advance", async () => {
  const log: number[] = [];
  const { player, calls, tick, state } = rig(async (i) => {
    log.push(i);
    return audio;
  });
  player.toggle();
  await next();
  const first = tick();
  first(playing);
  assert.deepEqual(log, [0]);
  assert.equal(state().truncated, true);
  player.toggle();
  assert.equal(state().phase, "paused");
  player.toggle();
  player.seek(0.5);
  const ended = { ...playing, didJustFinish: true, playing: false };
  first(ended);
  first(ended);
  await next();
  assert.equal(state().segment, 1);
  first(ended);
  tick()(ended);
  await next();
  assert.deepEqual(log, [0, 1]);
  assert.deepEqual(calls, [
    "play",
    "pause",
    "play",
    "10",
    "dispose",
    "play",
    "dispose",
  ]);
  assert.equal(state().phase, "idle");
});
test("a second memo replaces the first and microphone handoff releases the player", async () => {
  const one = rig();
  const two = rig();
  one.player.toggle();
  await next();
  two.player.toggle();
  await next();
  assert.deepEqual(one.calls, ["play", "dispose"]);
  assert.equal(one.state().phase, "idle");
  stopMemo();
  assert.deepEqual(two.calls, ["play", "dispose"]);
});
test("engine rejection leaves the memo retryable and playback errors tear down", async () => {
  let attempts = 0;
  const { player, calls, tick, state } = rig(async () => {
    if (!attempts++) throw Error("Voice unavailable");
    return audio;
  });
  player.toggle();
  await next();
  assert.equal(state().problem, "Voice unavailable");
  player.toggle();
  await next();
  tick()({ ...playing, error: "decode" });
  assert.deepEqual(calls, ["play", "dispose"]);
  assert.ok(state().problem);
});
test("an invalidated native resource cannot break navigation cleanup", async () => {
  let disposed = 0;
  const player = memoPlayer(
    {
      segments,
      audio: async () => audio,
      clip: () => ({
        listen() {},
        play() {},
        pause() {},
        seek: async () => {},
        dispose() {
          disposed++;
          throw Error("released");
        },
      }),
    },
    () => {},
  );
  player.toggle();
  await next();
  assert.doesNotThrow(() => player.stop());
  stopMemo();
  assert.equal(disposed, 1);
});
