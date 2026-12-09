// CDP performance tracing and V8 heap snapshot capture for `atlas-verify.mjs`.
import { readFileSync, writeFileSync } from "node:fs";
import { relative, resolve } from "node:path";

const TRACE_CATEGORIES = [
  "devtools.timeline",
  "v8.execute",
  "blink.user_timing",
  "disabled-by-default-devtools.timeline",
  "disabled-by-default-devtools.timeline.frame",
].join(",");

const TASK_EVENTS = new Set(["RunTask", "ThreadControllerImpl::RunTask"]);
const SCRIPT_EVENTS = new Set(["EvaluateScript", "FunctionCall", "V8.Execute"]);
const LAYOUT_EVENTS = new Set(["Layout", "UpdateLayoutTree", "RecalculateStyles"]);
const PAINT_EVENTS = new Set(["Paint", "CompositeLayers", "RasterTask"]);
const FRAME_BUDGET_MS = 16.67;
const LONG_TASK_MS = 50;

/** Summarizes a Chrome trace JSON payload on its renderer main thread. */
export function summarizeTrace(trace) {
  const events = Array.isArray(trace) ? trace : (trace?.traceEvents ?? []);
  const mainThread = events.find(
    (e) => e.ph === "M" && e.name === "thread_name" && e.args?.name === "CrRendererMain",
  );
  const mainEvents = mainThread
    ? events.filter((e) => e.pid === mainThread.pid && e.tid === mainThread.tid)
    : events;
  let longTasks = 0;
  let overFrameBudget = 0;
  let maxTaskMs = 0;
  let totalBlockingTimeMs = 0;
  let scriptMs = 0;
  let layoutMs = 0;
  let paintMs = 0;
  for (const event of mainEvents) {
    if (event.ph !== "X" || typeof event.dur !== "number") continue;
    const ms = event.dur / 1000;
    if (TASK_EVENTS.has(event.name)) {
      if (ms > maxTaskMs) maxTaskMs = ms;
      if (ms > FRAME_BUDGET_MS) overFrameBudget += 1;
      if (ms > LONG_TASK_MS) {
        longTasks += 1;
        totalBlockingTimeMs += ms - LONG_TASK_MS;
      }
    } else if (SCRIPT_EVENTS.has(event.name)) scriptMs += ms;
    else if (LAYOUT_EVENTS.has(event.name)) layoutMs += ms;
    else if (PAINT_EVENTS.has(event.name)) paintMs += ms;
  }
  const round = (n) => Math.round(n * 10) / 10;
  return {
    events: events.length,
    longTasks,
    overFrameBudget,
    maxTaskMs: round(maxTaskMs),
    totalBlockingTimeMs: round(totalBlockingTimeMs),
    scriptMs: round(scriptMs),
    layoutMs: round(layoutMs),
    paintMs: round(paintMs),
  };
}

const STRING_NODE_TYPES = new Set(["string", "concatenated string", "sliced string"]);

function bucketName(typeName, rawName) {
  if (STRING_NODE_TYPES.has(typeName)) return "(string)";
  const clean = (rawName || "(anonymous)").replace(/\s+/g, " ").trim();
  return clean.length > 60 ? `${clean.slice(0, 57)}...` : clean;
}

/** Summarizes a V8 `.heapsnapshot` JSON text into totals and per-constructor counts and bytes. */
export function summarizeHeap(snapshotText) {
  const data = JSON.parse(snapshotText);
  const fields = data.snapshot?.meta?.node_fields ?? [];
  const types = data.snapshot?.meta?.node_types?.[0] ?? [];
  const stride = fields.length;
  const typeIdx = fields.indexOf("type");
  const nameIdx = fields.indexOf("name");
  const sizeIdx = fields.indexOf("self_size");
  if (stride <= 0 || nameIdx < 0 || sizeIdx < 0)
    throw new Error("invalid V8 heap snapshot: missing node_fields");
  const nodes = data.nodes ?? [];
  const strings = data.strings ?? [];
  const byName = new Map();
  let totalBytes = 0;
  const nodeCount = Math.floor(nodes.length / stride);
  for (let i = 0; i < nodes.length; i += stride) {
    const typeName = typeIdx >= 0 ? (types[nodes[i + typeIdx]] ?? "") : "";
    const name = bucketName(typeName, strings[nodes[i + nameIdx]]);
    const bytes = nodes[i + sizeIdx] ?? 0;
    totalBytes += bytes;
    const entry = byName.get(name) ?? { name, count: 0, bytes: 0 };
    entry.count += 1;
    entry.bytes += bytes;
    byName.set(name, entry);
  }
  const top = [...byName.values()].sort((a, b) => b.bytes - a.bytes).slice(0, 10);
  return { nodeCount, totalBytes, byName, top };
}

/** Computes net memory and top constructor growth between two `summarizeHeap` outputs. */
export function diffHeaps(before, after) {
  const deltas = [];
  for (const [name, now] of after.byName) {
    const was = before.byName.get(name) ?? { count: 0, bytes: 0 };
    const deltaBytes = now.bytes - was.bytes;
    const deltaCount = now.count - was.count;
    if (deltaBytes > 0) deltas.push({ name, deltaCount, deltaBytes });
  }
  deltas.sort((a, b) => b.deltaBytes - a.deltaBytes);
  return {
    deltaBytes: after.totalBytes - before.totalBytes,
    deltaNodes: after.nodeCount - before.nodeCount,
    topGrowth: deltas.slice(0, 10),
  };
}

/** Captures a CDP performance trace of the main window for `--ms` milliseconds (default 3000). */
export async function traceCommand({ state, args, flags, withMain, evidencePath, fail, repo }) {
  const name = args[0];
  if (!name) fail("trace needs <evidence path>, e.g. trace home/idle --ms 3000");
  const durationMs = Number(flags.ms ?? "3000");
  if (!Number.isFinite(durationMs) || durationMs < 100 || durationMs > 60_000)
    fail("--ms needs a duration between 100 and 60000 milliseconds");
  const file = evidencePath(state, name, ".trace.json");
  const raw = await withMain(state, async (page) => {
    const session = await page.context().newCDPSession(page);
    try {
      const done = new Promise((resolveDone) =>
        session.once("Tracing.tracingComplete", resolveDone),
      );
      await session.send("Tracing.start", {
        categories: TRACE_CATEGORIES,
        transferMode: "ReturnAsStream",
      });
      await new Promise((r) => setTimeout(r, durationMs));
      await session.send("Tracing.end");
      const { stream } = await done;
      const chunks = [];
      for (;;) {
        const part = await session.send("IO.read", { handle: stream });
        if (part.data) chunks.push(part.data);
        if (part.eof) break;
      }
      await session.send("IO.close", { handle: stream });
      return chunks.join("");
    } finally {
      await session.detach();
    }
  });
  writeFileSync(file, raw);
  const s = summarizeTrace(JSON.parse(raw));
  console.log(
    `trace (${durationMs} ms): ${s.events} events, long tasks (>50ms) ${s.longTasks}, ` +
      `over 16.7ms ${s.overFrameBudget}, max task ${s.maxTaskMs} ms, ` +
      `TBT ${s.totalBlockingTimeMs} ms (script ${s.scriptMs} ms, layout ${s.layoutMs} ms, paint ${s.paintMs} ms)`,
  );
  console.log(relative(repo, file));
}

/** Forces V8 GC and captures a `.heapsnapshot` over CDP, optionally diffing an earlier snapshot. */
export async function heapCommand({ state, args, flags, withMain, evidencePath, fail, repo }) {
  const name = args[0];
  if (!name) fail("heap needs <evidence path>, e.g. heap home/after [--diff <earlier.heapsnapshot>]");
  const file = evidencePath(state, name, ".heapsnapshot");
  const raw = await withMain(state, async (page) => {
    const session = await page.context().newCDPSession(page);
    const chunks = [];
    const onChunk = ({ chunk }) => chunks.push(chunk);
    try {
      await session.send("HeapProfiler.enable");
      await session.send("HeapProfiler.collectGarbage");
      session.on("HeapProfiler.addHeapSnapshotChunk", onChunk);
      await session.send("HeapProfiler.takeHeapSnapshot", { reportProgress: false });
      return chunks.join("");
    } finally {
      session.off("HeapProfiler.addHeapSnapshotChunk", onChunk);
      await session.detach();
    }
  });
  writeFileSync(file, raw);
  const after = summarizeHeap(raw);
  const mb = (bytes) => (bytes / 1e6).toFixed(2);
  const topWords = after.top
    .slice(0, 5)
    .map((entry) => `${entry.name} ${(entry.bytes / 1e3).toFixed(0)} KB (${entry.count})`)
    .join(", ");
  console.log(`heap: ${mb(after.totalBytes)} MB across ${after.nodeCount} nodes; top: ${topWords}`);
  if (flags.diff) {
    const beforePath = resolve(repo, flags.diff);
    const before = summarizeHeap(readFileSync(beforePath, "utf8"));
    const diff = diffHeaps(before, after);
    const sign = diff.deltaBytes >= 0 ? "+" : "";
    const growth = diff.topGrowth
      .slice(0, 5)
      .map((g) => `${g.name} +${(g.deltaBytes / 1e3).toFixed(0)} KB (+${g.deltaCount})`)
      .join(", ");
    console.log(
      `diff vs ${relative(repo, beforePath)}: ${sign}${mb(diff.deltaBytes)} MB ` +
        `(${diff.deltaNodes >= 0 ? "+" : ""}${diff.deltaNodes} nodes); top growth: ${growth || "none"}`,
    );
  }
  console.log(relative(repo, file));
}
