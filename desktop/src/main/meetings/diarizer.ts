// Who spoke when on the far end of a take, on this Mac: NVIDIA Nemotron 3 Diarization as
// FluidAudio's CoreML bundle, downloaded once into ~/.atlas/models (never inside the app, which
// every
// self-update downloads whole), each file checked against its sha256 before it is loaded.

import { execFile } from "node:child_process";
import { helperEnvironment } from "../helper/unpacking";
import { createHash } from "node:crypto";
import { createReadStream, createWriteStream, existsSync, statSync } from "node:fs";
import { mkdir, readdir, rename, rm, stat, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";
import type { SpeakerTurn } from "../../contract/generated";
import { isRecord } from "../../shared/narrow";

export interface ModelFile {
  path: string;
  to: string;
  sha256: string;
  bytes: number;
}

const BUNDLE = "Nemotron3Diarizer_c128_split_w8a8.mlmodelc";

/** FluidInference/nemotron-3-diarization-coreml, rebuilt from NVIDIA's general-access
 *  checkpoint (OpenMDW-1.1) on 2026-09-23. Changing a byte here is a model upgrade. */
export const DIARIZER_MODEL = {
  repo: "FluidInference/nemotron-3-diarization-coreml",
  rev: "53445f72d5735e33406ccce7b92116bce7ab1ab7",
  folder: "nemotron3-c128-split-w8a8-53445f72",
  files: [
    {
      path: `split/${BUNDLE}/analytics/coremldata.bin`,
      to: `${BUNDLE}/analytics/coremldata.bin`,
      sha256: "9522ac23edf90deb9bc4d3ef97ca435a90df499d346c4806351784b5a8decb60",
      bytes: 243,
    },
    {
      path: `split/${BUNDLE}/coremldata.bin`,
      to: `${BUNDLE}/coremldata.bin`,
      sha256: "777c6c6240baef5973b99b6984e9bb3a1f6a4812de28d3c65317be8911491421",
      bytes: 605,
    },
    {
      path: `split/${BUNDLE}/model.mil`,
      to: `${BUNDLE}/model.mil`,
      sha256: "fdc429dae043fd0e10c9c91408a6002df6b90c71ef5c30877c56f7796abb6c53",
      bytes: 759_134,
    },
    {
      path: `split/${BUNDLE}/weights/weight.bin`,
      to: `${BUNDLE}/weights/weight.bin`,
      sha256: "9a4c5de6ba011560713206b76c357d99ee596d1f1a58c66368b82834f9e12f95",
      bytes: 99_249_792,
    },
    {
      path: "learnable_sil_emb.bin",
      to: "learnable_sil_emb.bin",
      sha256: "d4417b3c0eabdf7c47032fac2b5b5a7ee83d819a6ddda8fd8eaf74e2b5cc4ac7",
      bytes: 2_048,
    },
    {
      path: "pre_encode_proj_t.bin",
      to: "pre_encode_proj_t.bin",
      sha256: "eb15b89e7af9813331a7d8db02e83e30bf97463d272c748e72086bafd4e81c60",
      bytes: 2_097_152,
    },
  ] satisfies ModelFile[],
};

const COMPLETE = ".complete";
const MODEL_FAMILY = "nemotron3-";

export interface DiarizerModelDeps {
  home?: string;
  fetchImpl?: typeof fetch;
  model?: { repo: string; rev: string; folder: string; files: ModelFile[] };
  log?: (msg: string) => void;
  fileTimeoutMs?: number;
}

export function diarizerModelDir(deps: DiarizerModelDeps = {}): string {
  return join(deps.home ?? homedir(), ".atlas", "models", (deps.model ?? DIARIZER_MODEL).folder);
}

/** The model folder when it is complete and every file is still there at its size, else null: a
 * damaged folder reads as missing, so the next `ensureDiarizerModel` replaces it. */
export function diarizerModelReady(deps: DiarizerModelDeps = {}): string | null {
  const dir = diarizerModelDir(deps);
  if (!existsSync(join(dir, COMPLETE))) return null;
  const intact = (deps.model ?? DIARIZER_MODEL).files.every(
    (f) => statSync(join(dir, f.to), { throwIfNoEntry: false })?.size === f.bytes,
  );
  return intact ? dir : null;
}

const inflight = new Map<string, Promise<string | null>>();

/**
 * Download and verify the model once; callers during a download share it. Never
 * throws: resolves the folder, or null (logged) — the next call tries again.
 */
export function ensureDiarizerModel(deps: DiarizerModelDeps = {}): Promise<string | null> {
  const ready = diarizerModelReady(deps);
  if (ready) return Promise.resolve(ready);
  const dir = diarizerModelDir(deps);
  let running = inflight.get(dir);
  if (!running) {
    running = download(deps)
      .catch((err) => {
        deps.log?.(`speaker model download failed (will retry later): ${err}`);
        return null;
      })
      .finally(() => inflight.delete(dir));
    inflight.set(dir, running);
  }
  return running;
}

/** A stalled connection must not hold the model hostage for the whole session:
 *  past this, a file's download fails and the next take tries again. Generous
 *  for the 99 MB weight file on a slow line (~0.5 Mbit/s). */
export const MODEL_FILE_TIMEOUT_MS = 30 * 60_000;

async function sha256File(path: string): Promise<string> {
  const hash = createHash("sha256");
  await pipeline(createReadStream(path), hash);
  return hash.digest("hex");
}

async function downloadFile(
  fetchImpl: typeof fetch,
  url: string,
  file: ModelFile,
  out: string,
  timeoutMs: number,
): Promise<void> {
  await mkdir(dirname(out), { recursive: true });
  let existing = await stat(out).then(
    (s) => s.size,
    () => 0,
  );
  if (existing === file.bytes) {
    if ((await sha256File(out)) === file.sha256) return;
    await rm(out, { force: true });
    existing = 0;
  } else if (existing > file.bytes) {
    await rm(out, { force: true });
    existing = 0;
  }
  // The signal also cuts the body stream, so a transfer that stalls mid-file fails too.
  const headers: Record<string, string> = existing > 0 ? { Range: `bytes=${existing}-` } : {};
  let res = await fetchImpl(url, { headers, signal: AbortSignal.timeout(timeoutMs) });
  if (res.status === 416 && existing > 0) {
    await rm(out, { force: true });
    existing = 0;
    res = await fetchImpl(url, { signal: AbortSignal.timeout(timeoutMs) });
  }
  if (!res.ok || !res.body) throw new Error(`${file.path}: HTTP ${res.status}`);
  const range = res.headers.get("content-range");
  const resuming =
    existing > 0 && res.status === 206 && (!range || range.startsWith(`bytes ${existing}-`));
  const flags = resuming ? "a" : "w";
  await pipeline(Readable.fromWeb(res.body), createWriteStream(out, { flags }));
  const finalSize = (await stat(out)).size;
  if (finalSize !== file.bytes || (await sha256File(out)) !== file.sha256) {
    await rm(out, { force: true });
    throw new Error(`${file.path}: checksum mismatch`);
  }
}

async function download(deps: DiarizerModelDeps): Promise<string> {
  const model = deps.model ?? DIARIZER_MODEL;
  const fetchImpl = deps.fetchImpl ?? fetch;
  const dir = diarizerModelDir(deps);
  const tmp = `${dir}.partial`;
  const timeoutMs = deps.fileTimeoutMs ?? MODEL_FILE_TIMEOUT_MS;
  for (const file of model.files) {
    const url = `https://huggingface.co/${model.repo}/resolve/${model.rev}/${file.path}`;
    await downloadFile(fetchImpl, url, file, join(tmp, file.to), timeoutMs);
  }
  await writeFile(join(tmp, COMPLETE), `${model.rev}\n`);
  await rm(dir, { recursive: true, force: true });
  await rename(tmp, dir);
  const models = dirname(dir);
  for (const name of await readdir(models).catch(() => [] as string[])) {
    if (name !== model.folder && name.startsWith(MODEL_FAMILY))
      await rm(join(models, name), { recursive: true, force: true });
  }
  deps.log?.(`speaker model ready: ${dir}`);
  return dir;
}

export type { SpeakerTurn };

export type ExecHelper = (
  file: string,
  args: string[],
  opts: { timeout: number; maxBuffer: number },
) => Promise<{ stdout: string }>;

/** An hour of audio runs in ~10 s on the Neural Engine; the first run also compiles
 *  the model. Past this the take uploads without a timeline. */
const DIARIZE_TIMEOUT_MS = 10 * 60_000;

const execHelper: ExecHelper = (file, args, opts) =>
  new Promise((resolve, reject) =>
    execFile(file, args, { ...opts, windowsHide: true, env: helperEnvironment() }, (err, stdout) =>
      err ? reject(err) : resolve({ stdout }),
    ),
  );

/** Run the helper's `diarize` on a take. Throws on any failure (the caller skips). */
export async function diarizeTake(
  helperPath: string,
  audioPath: string,
  modelDir: string,
  exec: ExecHelper = execHelper,
): Promise<SpeakerTurn[]> {
  const { stdout } = await exec(helperPath, ["diarize", audioPath, modelDir], {
    timeout: DIARIZE_TIMEOUT_MS,
    maxBuffer: 16 * 1024 * 1024,
  });
  // The timeline is the helper's last line; anything a framework printed before it is ignored.
  const last = stdout.trim().split("\n").pop() ?? "";
  const printed: unknown = JSON.parse(last);
  if (!isRecord(printed) || !Array.isArray(printed.turns))
    throw new Error("helper printed no turns");
  const turns: unknown[] = printed.turns;
  return turns.filter(isSpeakerTurn);
}

function isSpeakerTurn(turn: unknown): turn is SpeakerTurn {
  return (
    isRecord(turn) &&
    typeof turn.start === "number" &&
    Number.isFinite(turn.start) &&
    typeof turn.end === "number" &&
    Number.isFinite(turn.end) &&
    turn.end > turn.start &&
    typeof turn.speaker === "number" &&
    Number.isInteger(turn.speaker) &&
    turn.speaker >= 0 &&
    turn.speaker < 8
  );
}

/** The uploader's speakers seam: the model when it is on disk (else its download starts and this
 * take goes without), then the helper's timeline. */
export function takeSpeakers(
  helperPath: string,
  deps: DiarizerModelDeps & { exec?: ExecHelper } = {},
): (audioPath: string) => Promise<{ turns: SpeakerTurn[] } | { skipped: string }> {
  return async (audioPath) => {
    const modelDir = diarizerModelReady(deps);
    if (!modelDir) {
      void ensureDiarizerModel(deps);
      return { skipped: "the speaker model is still downloading" };
    }
    const turns = await diarizeTake(helperPath, audioPath, modelDir, deps.exec);
    return turns.length > 0 ? { turns } : { skipped: "no far-end speech found" };
  };
}
