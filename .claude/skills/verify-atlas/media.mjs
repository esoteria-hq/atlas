// `frames <video>` and `audio-check <audio>`: inspect recorded clips and audio evidence directly
// with ffmpeg/ffprobe without hand-rolling commands.
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync } from "node:fs";
import { dirname, extname, isAbsolute, relative, resolve } from "node:path";

export const VIDEO_EXTENSIONS = new Set([".mp4", ".gif", ".webm"]);
const DEFAULT_FRAME_COUNT = 9;
const MAX_FRAME_COUNT = 16;
const TILE_WIDTH = 640;
const SILENCE_THRESHOLD_DB = -50;
const CLIPPING_THRESHOLD_DB = -0.1;

/** Evenly spaced frame indices from 0 through `totalFrames - 1`, always keeping first and last. */
export function sampleIndices(totalFrames, requestedCount = DEFAULT_FRAME_COUNT) {
  if (!Number.isFinite(totalFrames) || totalFrames <= 0) return [];
  const total = Math.floor(totalFrames);
  const clamped = Math.max(1, Math.min(MAX_FRAME_COUNT, Math.floor(requestedCount), total));
  if (clamped === 1 || total === 1) return [0];
  const indices = [];
  for (let i = 0; i < clamped; i++) {
    const index = Math.round((i * (total - 1)) / (clamped - 1));
    if (indices.at(-1) !== index) indices.push(index);
  }
  return indices;
}

/** Grid dimensions for `count` tiles, using 2x2 for 4 frames and up to 3 columns by default. */
export function gridDimensions(count, requestedCols) {
  const safeCount = Math.max(1, Math.floor(count));
  const defaultCols = safeCount === 4 ? 2 : 3;
  const cols = Math.max(1, Math.min(safeCount, Math.floor(requestedCols ?? defaultCols)));
  const rows = Math.ceil(safeCount / cols);
  return { cols, rows };
}

/** Default contact-sheet path beside the video: `flow.mp4` -> `flow-frames.png`. */
export function defaultContactSheetPath(inputPath) {
  const ext = extname(inputPath);
  const stem = ext ? inputPath.slice(0, -ext.length) : inputPath;
  return `${stem}-frames.png`;
}

function parseDb(value) {
  if (!value) return null;
  const num = Number(value);
  if (!Number.isFinite(num)) return null;
  return Object.is(num, -0) ? 0 : num;
}

/** Parses ffmpeg's `volumedetect` stderr lines into mean and max dB values. */
export function parseVolumeDetect(stderr) {
  const meanMatch = /mean_volume:\s*([^\s]+)\s*dB/i.exec(stderr);
  const maxMatch = /max_volume:\s*([^\s]+)\s*dB/i.exec(stderr);
  return {
    meanVolumeDb: parseDb(meanMatch?.[1]),
    maxVolumeDb: parseDb(maxMatch?.[1]),
  };
}

/** Combines ffprobe JSON and volumedetect stderr into a structured audio inspection report. */
export function summarizeAudio(probe, volumeStderr, displayPath) {
  const stream = probe?.streams?.[0];
  if (!stream) throw new Error(`no audio stream found in ${displayPath}`);
  const rawDuration = Number(stream.duration ?? probe?.format?.duration);
  const durationSeconds = Number.isFinite(rawDuration) ? Math.round(rawDuration * 1000) / 1000 : 0;
  const { meanVolumeDb, maxVolumeDb } = parseVolumeDetect(volumeStderr);
  return {
    path: displayPath,
    format: String(probe?.format?.format_name ?? "unknown"),
    codec: String(stream.codec_name ?? "unknown"),
    durationSeconds,
    channels: Number(stream.channels ?? 0),
    sampleRate: Number(stream.sample_rate ?? 0),
    meanVolumeDb,
    maxVolumeDb,
    silent: maxVolumeDb === null || maxVolumeDb <= SILENCE_THRESHOLD_DB,
    clipped: maxVolumeDb !== null && maxVolumeDb >= CLIPPING_THRESHOLD_DB,
  };
}

function displayPathFor(filePath, root) {
  const rel = relative(root, filePath);
  return rel && !rel.startsWith("..") && !isAbsolute(rel) ? rel : filePath;
}

function requireTool(name, fail) {
  if (spawnSync(name, ["-version"], { stdio: "ignore" }).status !== 0)
    fail(`needs ${name} (brew install ffmpeg on the Mac; the Linux container has it)`);
}

function parsePositiveInt(raw, flagName, fail) {
  if (raw === undefined) return undefined;
  const parsed = Number(raw);
  if (!Number.isInteger(parsed) || parsed < 1) fail(`--${flagName} needs a positive whole number`);
  return parsed;
}

function probeVideo(filePath, displayPath, fail) {
  const res = spawnSync(
    "ffprobe",
    [
      "-v",
      "error",
      "-select_streams",
      "v:0",
      "-count_frames",
      "-show_entries",
      "stream=nb_read_frames,duration,width,height",
      "-show_entries",
      "format=duration",
      "-of",
      "json",
      filePath,
    ],
    { encoding: "utf8" },
  );
  if (res.status !== 0) fail(`ffprobe failed: ${res.stderr.trim() || "unable to read video"}`);
  const parsed = JSON.parse(res.stdout || "{}");
  const stream = parsed.streams?.[0];
  if (!stream) fail(`no video stream found in ${displayPath}`);
  const totalFrames = Number(stream.nb_read_frames);
  const rawDuration = Number(stream.duration ?? parsed.format?.duration);
  const durationSeconds = Number.isFinite(rawDuration) ? rawDuration : null;
  if (!Number.isFinite(totalFrames) || totalFrames < 1)
    fail(`could not count frames in ${displayPath}`);
  return { totalFrames, durationSeconds };
}

function renderContactSheet(filePath, outPath, indices, cols, rows, withTimestamp) {
  const selectExpr = indices.map((n) => `eq(n\\,${n})`).join("+");
  const filters = [`select='${selectExpr}'`, `scale=${TILE_WIDTH}:-2`];
  if (withTimestamp) {
    filters.push(
      "drawtext=text='%{pts\\:flt}s':x=8:y=8:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.65:boxborderw=4",
    );
  }
  filters.push(`tile=${cols}x${rows}:padding=8:margin=8:color=0x1f2328`);
  return spawnSync(
    "ffmpeg",
    [
      "-y",
      "-loglevel",
      "error",
      "-i",
      filePath,
      "-vf",
      filters.join(","),
      "-vsync",
      "vfr",
      "-frames:v",
      "1",
      outPath,
    ],
    { encoding: "utf8" },
  );
}

/** `frames <video> [--count <n>] [--cols <n>] [--out <path>]`: render a timestamped frame grid PNG. */
export function framesCommand(args, flags, { fail, root }) {
  const target = args[0];
  if (!target) fail("frames needs a video path, e.g. frames .verify/<run>/evidence/home/flow.mp4");
  const full = resolve(target);
  if (!existsSync(full)) fail(`${target} doesn't exist`);
  const ext = extname(full).toLowerCase();
  if (!VIDEO_EXTENSIONS.has(ext))
    fail(`${target} isn't a video (${[...VIDEO_EXTENSIONS].join(" ")})`);
  const count = parsePositiveInt(flags.count, "count", fail) ?? DEFAULT_FRAME_COUNT;
  const requestedCols = parsePositiveInt(flags.cols, "cols", fail);
  requireTool("ffmpeg", fail);
  requireTool("ffprobe", fail);

  const display = displayPathFor(full, root);
  const { totalFrames, durationSeconds } = probeVideo(full, display, fail);
  const indices = sampleIndices(totalFrames, count);
  const { cols, rows } = gridDimensions(indices.length, requestedCols);
  const outPath = resolve(flags.out ?? defaultContactSheetPath(full));
  mkdirSync(dirname(outPath), { recursive: true });

  let rendered = renderContactSheet(full, outPath, indices, cols, rows, true);
  if (rendered.status !== 0) {
    rendered = renderContactSheet(full, outPath, indices, cols, rows, false);
  }
  if (rendered.status !== 0) fail(`ffmpeg failed: ${rendered.stderr.trim()}`);

  const unit = indices.length === 1 ? "frame" : "frames";
  const span = durationSeconds !== null ? ` from ${durationSeconds.toFixed(1)}s clip` : "";
  return [
    `${indices.length} ${unit} (${cols}x${rows})${span}`,
    displayPathFor(outPath, root),
  ].join("\n");
}

/** `audio-check <audio>`: probe format/duration/channels and measure volume/silence with ffmpeg. */
export function audioCheckCommand(args, { fail, root }) {
  const target = args[0];
  if (!target) fail("audio-check needs an audio path, e.g. audio-check call.wav");
  const full = resolve(target);
  if (!existsSync(full)) fail(`${target} doesn't exist`);
  requireTool("ffmpeg", fail);
  requireTool("ffprobe", fail);

  const probeRes = spawnSync(
    "ffprobe",
    [
      "-v",
      "error",
      "-select_streams",
      "a:0",
      "-show_entries",
      "stream=codec_name,channels,sample_rate,duration",
      "-show_entries",
      "format=format_name,duration",
      "-of",
      "json",
      full,
    ],
    { encoding: "utf8" },
  );
  if (probeRes.status !== 0)
    fail(`ffprobe failed: ${probeRes.stderr.trim() || "unable to read audio"}`);
  const probe = JSON.parse(probeRes.stdout || "{}");
  const display = displayPathFor(full, root);
  if (!probe.streams?.length) fail(`no audio stream found in ${display}`);

  const volRes = spawnSync(
    "ffmpeg",
    ["-hide_banner", "-i", full, "-af", "volumedetect", "-f", "null", "-"],
    { encoding: "utf8" },
  );
  if (volRes.status !== 0)
    fail(`ffmpeg volumedetect failed: ${volRes.stderr.trim() || "unable to inspect audio"}`);

  try {
    return JSON.stringify(summarizeAudio(probe, volRes.stderr, display), null, 2);
  } catch (error) {
    fail(error.message);
  }
}
