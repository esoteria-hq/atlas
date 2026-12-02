// `record start <path>` and `record stop`: a video of the main window, for a change pictures can't
// show (an animation, a timing, a flow across several steps). A worker in its own process group
// takes the window's frames over DevTools (Page.startScreencast) until `stop`, which turns them
// into evidence/<path>.gif, which GitHub plays inline, and evidence/<path>.mp4, the full clip.
import { spawn, spawnSync } from "node:child_process";
import {
  appendFileSync,
  existsSync,
  linkSync,
  mkdirSync,
  openSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { alive, stopGroup } from "./processes.mjs";

const HERE = fileURLToPath(import.meta.url);
// A GIF wider than this reads no better on a PR page and only grows the file.
const GIF_WIDTH = 1000;
const GIF_FPS = 10;
// GitHub shows a larger picture only as a link.
const GIF_WARN_BYTES = 10 * 1024 * 1024;
const START_LIMIT_MS = 10_000;
// A longer clip is no longer a PR's evidence; what comes after is left out, and stop says so.
const LONGEST_SECONDS = 600;

// The clip's frames a second: a screencast sends a frame only when the window changed, so each
// tick shows the latest frame, and the clip lasts exactly as long as the recording.
const CLIP_FPS = 20;

/** Each tick's frame at `fps` from the first frame until `end` (seconds): the latest frame that had
 * come by then. */
export function timeline(frames, end, fps) {
  if (!frames.length) return [];
  const start = frames[0].time;
  const ticks = Math.max(1, Math.round((end - start) * fps));
  const shown = [];
  let next = 0;
  for (let i = 0; i < ticks; i++) {
    const at = start + i / fps + 1e-9;
    while (next + 1 < frames.length && frames[next + 1].time <= at) next++;
    shown.push(frames[next].file);
  }
  return shown;
}

/** The ffmpeg arguments that make the mp4 and the GIF from the numbered ticks `s%06d.jpg`. */
export function encodeArgs(mp4, gif) {
  const ticks = ["-y", "-loglevel", "error", "-framerate", String(CLIP_FPS), "-i", "s%06d.jpg"];
  return [
    [
      ...ticks, "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
      "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", mp4,
    ],
    [
      ...ticks, "-vf",
      `fps=${GIF_FPS},scale='min(${GIF_WIDTH},iw)':-1:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer`,
      gif,
    ],
  ];
}

const framesDir = (state) => join(state.dir, "recording");

/** The frames a worker wrote, one JSON line each as it came (`frames.jsonl`), so a worker that
 * stopped any way (stop, the window closing, a kill mid-line) leaves every whole line readable. */
export function readFrames(dir) {
  const file = join(dir, "frames.jsonl");
  if (!existsSync(file)) return [];
  return readFileSync(file, "utf8")
    .split("\n")
    .flatMap((line) => {
      try {
        return [JSON.parse(line)];
      } catch {
        return [];
      }
    });
}

/** Starts recording the main window, whose address is `url`, into evidence/<path>.{gif,mp4}. */
export async function startRecording(state, path, url, { writeState, fail }) {
  if (!path) fail("record start needs a name, e.g. record start home/new-card");
  if (state.recording && alive(state.recording.pid))
    fail(`already recording ${state.recording.path}; record stop first`);
  if (spawnSync("ffmpeg", ["-version"]).status !== 0)
    fail("record needs ffmpeg (brew install ffmpeg on the Mac; the Linux container has it)");
  const dir = framesDir(state);
  rmSync(dir, { recursive: true, force: true });
  mkdirSync(dir, { recursive: true });
  const log = join(state.dir, "logs", "record.log");
  mkdirSync(dirname(log), { recursive: true });
  const out = openSync(log, "a");
  const child = spawn(process.execPath, [HERE, "--worker", String(state.cdpPort), url, dir], {
    detached: true,
    stdio: ["ignore", out, out],
  });
  child.unref();
  const ready = join(dir, "started");
  const until = Date.now() + START_LIMIT_MS;
  while (!existsSync(ready)) {
    if (!alive(child.pid) || Date.now() > until) {
      await stopGroup(child.pid);
      fail(`the recorder didn't start; see ${log}`);
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  writeState(state.dir, { ...state, recording: { pid: child.pid, path } });
  return `recording the main window into evidence/${path}.gif and .mp4; record stop ends it`;
}

/** Stops the recording and writes its GIF and mp4; what it wrote, as lines to print. Throws when
 * nothing can be made, so `down` carries on stopping the run. */
export async function stopRecording(state, { writeState, evidencePath, repo }) {
  const recording = state.recording;
  if (!recording) throw new Error("nothing is recording; record start <name> first");
  const end = Date.now() / 1000;
  await stopGroup(recording.pid);
  writeState(state.dir, { ...state, recording: undefined });
  const dir = framesDir(state);
  const frames = readFrames(dir);
  if (!frames.length)
    throw new Error(
      "the window sent no frames: keep it on screen and unhidden (a covered or minimised window " +
        "on a Mac paints nothing), or record in the Linux container",
    );
  const longest = frames[0].time + LONGEST_SECONDS;
  timeline(frames, Math.min(end, longest), CLIP_FPS).forEach((file, i) =>
    linkSync(join(dir, file), join(dir, `s${String(i).padStart(6, "0")}.jpg`)),
  );
  const mp4 = evidencePath(state, recording.path, ".mp4");
  const gif = evidencePath(state, recording.path, ".gif");
  for (const args of encodeArgs(mp4, gif)) {
    const made = spawnSync("ffmpeg", args, { cwd: dir, encoding: "utf8" });
    if (made.status !== 0) throw new Error(`ffmpeg failed: ${made.stderr.trim()}`);
  }
  rmSync(dir, { recursive: true, force: true });
  const seconds = (end - frames[0].time).toFixed(1);
  const lines = [`${frames.length} frames over ${seconds}s`, relative(repo, gif), relative(repo, mp4)];
  if (end > longest) lines.push(`note only the first ${LONGEST_SECONDS / 60} minutes were kept`);
  if (statSync(gif).size > GIF_WARN_BYTES)
    lines.push("note the GIF is over 10 MB: GitHub shows it as a link; record a shorter stretch");
  return lines;
}

/** `record start <path>` or `record stop`, on the run in `state`; what to print. */
export async function recordCommand(state, [what, path], withMain, tools) {
  if (what === "start") {
    const url = await withMain(state, async (page) => page.url());
    return startRecording(state, path, url, tools);
  }
  if (what === "stop") {
    try {
      return (await stopRecording(state, tools)).join("\n");
    } catch (error) {
      tools.fail(error.message);
    }
  }
  tools.fail("record start <name> | record stop");
}

// --- the worker -----------------------------------------------------------------------------

/** Takes the page at `url`'s frames into `dir`, a line in frames.jsonl each, until it is stopped
 * or the window goes. Each frame's time is this process's clock, as `stop`'s end is. */
async function worker(cdpPort, url, dir) {
  const pages = await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json();
  const page = pages.find((p) => p.type === "page" && p.url === url);
  if (!page) throw new Error(`no page at ${url}`);
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((done, failed) => {
    socket.onopen = done;
    socket.onerror = failed;
  });
  let id = 0;
  let count = 0;
  const send = (method, params = {}) => socket.send(JSON.stringify({ id: ++id, method, params }));
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.method !== "Page.screencastFrame") return;
    const { data: jpeg, sessionId } = message.params;
    const file = `f${String(count++).padStart(6, "0")}.jpg`;
    writeFileSync(join(dir, file), Buffer.from(jpeg, "base64"));
    appendFileSync(join(dir, "frames.jsonl"), `${JSON.stringify({ file, time: Date.now() / 1000 })}\n`);
    send("Page.screencastFrameAck", { sessionId });
  };
  send("Page.startScreencast", { format: "jpeg", quality: 85, everyNthFrame: 1 });
  writeFileSync(join(dir, "started"), "");
}

if (process.argv[2] === "--worker") {
  const [, , , cdpPort, url, dir] = process.argv;
  await worker(cdpPort, url, dir);
}
