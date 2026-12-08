// The renderer's React build, shared by the app, the website, the preview and the renderer's tests:
// React's compiler memoizes every component and hook, so a window re-renders only what a change
// touches. Production builds run Babel across worker threads so Vite uses every core on the runner.
import react from "@vitejs/plugin-react";
import { availableParallelism } from "node:os";
import { fileURLToPath } from "node:url";
import { Worker } from "node:worker_threads";
import type { Plugin, PluginOption, Rollup } from "vite";
import { createFilter } from "vite";

const INCLUDE_RE = /\.[tj]sx?$/;
const EXCLUDE_RE = /\/node_modules\//;
const WORKER_SCRIPT = fileURLToPath(
  new URL("./scripts/react-compiler-worker.mjs", import.meta.url),
);

interface WorkerReply {
  id: number;
  code?: string | null;
  map?: Rollup.SourceMapInput | null;
  error?: string;
}

interface PendingJob {
  resolve: (result: Rollup.TransformResult) => void;
  reject: (error: Error) => void;
}

function workerCount(): number {
  const fromEnv = Number(process.env.ATLAS_REACT_COMPILER_WORKERS);
  if (Number.isInteger(fromEnv) && fromEnv >= 1) return fromEnv;
  // Leave one core for Vite/Rollup on the main thread when the runner has multiple cores.
  return Math.max(1, availableParallelism() - 1);
}

function parallelReactCompiler(): Plugin {
  const filter = createFilter(INCLUDE_RE, EXCLUDE_RE);
  let root = process.cwd();
  let workers: Worker[] = [];
  let nextId = 1;
  let nextWorker = 0;
  const pending = new Map<number, PendingJob>();

  function ensureWorkers(): Worker[] {
    if (workers.length > 0) return workers;
    const count = workerCount();
    for (let i = 0; i < count; i += 1) {
      const worker = new Worker(WORKER_SCRIPT);
      worker.on("message", (reply: WorkerReply) => {
        const job = pending.get(reply.id);
        if (!job) return;
        pending.delete(reply.id);
        if (reply.error) {
          job.reject(new Error(reply.error));
        } else if (reply.code) {
          job.resolve({ code: reply.code, map: reply.map ?? null });
        } else {
          job.resolve(null);
        }
      });
      worker.on("error", (error: Error) => {
        for (const [id, job] of pending) {
          pending.delete(id);
          job.reject(error);
        }
      });
      workers.push(worker);
    }
    return workers;
  }

  async function stopWorkers(): Promise<void> {
    const running = workers;
    workers = [];
    await Promise.all(running.map((worker) => worker.terminate()));
  }

  return {
    name: "atlas:react-compiler-pool",
    apply: "build",
    enforce: "pre",
    configResolved(config) {
      root = config.root;
    },
    transform(code, fullId, options) {
      if (options?.ssr) return null;
      const filepath = fullId.split("?")[0] ?? fullId;
      if (!filter(filepath)) return null;
      const pool = ensureWorkers();
      const worker = pool[nextWorker % pool.length];
      nextWorker += 1;
      if (!worker) return null;
      const id = nextId;
      nextId += 1;
      return new Promise((resolve, reject) => {
        pending.set(id, { resolve, reject });
        worker.postMessage({ id, code, filepath, fullId, root });
      });
    },
    async buildEnd() {
      await stopWorkers();
    },
  };
}

export const rendererReact = (): PluginOption[] => [
  // Dev/serve uses @vitejs/plugin-react directly with Fast Refresh and React Compiler.
  ...react({ babel: { plugins: ["babel-plugin-react-compiler"] } }).map((plugin) => ({
    ...plugin,
    apply: "serve" as const,
  })),
  // Production builds keep @vitejs/plugin-react's JSX/warning config without single-thread Babel.
  ...react().map((plugin) => ({
    ...plugin,
    apply: "build" as const,
  })),
  parallelReactCompiler(),
];
