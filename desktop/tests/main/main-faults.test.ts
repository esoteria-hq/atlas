// A fault nothing in main caught (a throw in a callback, a promise nobody waits on) goes to the
// desktop's log with its stack, and Atlas keeps running instead of showing Electron's error dialog.
import { EventEmitter } from "node:events";
import { describe, expect, it } from "vitest";
import { keepMainAlive } from "../../src/main/main-faults";

function watched() {
  const process = new EventEmitter();
  const reported: string[] = [];
  keepMainAlive(process, (line) => reported.push(line));
  return { process, reported };
}

describe("a fault nothing in main caught", () => {
  it("logs an uncaught exception with its stack", () => {
    const { process, reported } = watched();
    const error = new TypeError("line.stop is not a function");

    process.emit("uncaughtException", error);

    expect(reported).toHaveLength(1);
    expect(reported[0]).toContain("[main] uncaught exception");
    expect(reported[0]).toContain("TypeError: line.stop is not a function");
    expect(reported[0]).toContain("main-faults.test.ts");
  });

  it("logs a rejection nobody handled, whatever it was rejected with", () => {
    const { process, reported } = watched();

    process.emit("unhandledRejection", new Error("ENOENT: device.json"));
    process.emit("unhandledRejection", { code: "EPIPE" });

    expect(reported[0]).toContain("[main] unhandled rejection");
    expect(reported[0]).toContain("ENOENT: device.json");
    expect(reported[1]).toContain("EPIPE");
  });

  it("never throws itself, even when the log can't be written", () => {
    const process = new EventEmitter();
    keepMainAlive(process, () => {
      throw new Error("disk full");
    });

    expect(() => process.emit("uncaughtException", new Error("boom"))).not.toThrow();
    expect(() => process.emit("unhandledRejection", "boom")).not.toThrow();
  });
});
