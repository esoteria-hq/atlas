// Worker thread for production React Compiler transforms (desktop/renderer-react.ts): runs Babel
// with babel-plugin-react-compiler off Vite's main thread so builds use every available core.
import { transformAsync } from "@babel/core";
import reactCompiler from "babel-plugin-react-compiler";
import process from "node:process";
import { parentPort } from "node:worker_threads";

const TS_RE = /\.tsx?$/;

if (!parentPort) process.exit(1);

parentPort.on("message", async ({ id, code, filepath, fullId, root }) => {
  try {
    const parserPlugins = [];
    if (!filepath.endsWith(".ts")) parserPlugins.push("jsx");
    if (TS_RE.test(filepath)) parserPlugins.push("typescript");
    const result = await transformAsync(code, {
      root,
      filename: fullId,
      sourceFileName: filepath,
      babelrc: false,
      configFile: false,
      retainLines: false,
      parserOpts: {
        sourceType: "module",
        allowAwaitOutsideFunction: true,
        plugins: parserPlugins,
      },
      generatorOpts: {
        importAttributesKeyword: "with",
        decoratorsBeforeExport: true,
      },
      plugins: [reactCompiler],
      sourceMaps: true,
    });
    parentPort.postMessage({
      id,
      code: result?.code ?? null,
      map: result?.map ?? null,
    });
  } catch (error) {
    parentPort.postMessage({
      id,
      error: error instanceof Error ? error.stack || error.message : String(error),
    });
  }
});
