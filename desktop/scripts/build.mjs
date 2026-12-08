#!/usr/bin/env node
// Builds the Electron app and the Canvas runtime side by side so both finish together.
import { spawn } from "node:child_process";
import { join } from "node:path";
import process from "node:process";

const DESKTOP = join(import.meta.dirname, "..");
const BUILDS = [
  ["bun", "run", "--silent", "app:build"],
  ["bun", "run", "--silent", "canvas:build"],
];

const codes = await Promise.all(
  BUILDS.map(
    ([program, ...args]) =>
      new Promise((resolve, reject) => {
        const child = spawn(program, args, { cwd: DESKTOP, stdio: "inherit" });
        child.once("error", reject);
        child.once("close", (code) => resolve(code ?? 1));
      }),
  ),
);

process.exitCode = codes.every((code) => code === 0) ? 0 : 1;
