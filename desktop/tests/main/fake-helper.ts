// A stand-in atlas-helper process: records request lines and lets a test write stdout or exit.
import { EventEmitter } from "node:events";
import type { HelperChild } from "../../src/main/helper/client";

export class FakeHelperChild implements HelperChild {
  readonly requests: Record<string, unknown>[] = [];
  readonly stdout = new EventEmitter();
  killed = false;
  /** Its stdin was closed, which ends a real helper. */
  ended = false;
  private readonly events = new EventEmitter();

  readonly stdin = {
    write: (chunk: string) => {
      for (const line of chunk.split("\n").filter(Boolean)) this.requests.push(JSON.parse(line));
    },
    end: () => {
      this.ended = true;
    },
  };

  on(event: "exit" | "error", listener: (error?: unknown) => void): this {
    this.events.on(event, listener);
    return this;
  }

  /** The process couldn't run at all (`code` as Node gives it: ENOENT for no binary there). */
  fail(code: string): void {
    this.events.emit("error", Object.assign(new Error(`spawn ${code}`), { code }));
  }

  kill(): void {
    this.killed = true;
    this.exit(null);
  }

  print(text: string): void {
    this.stdout.emit("data", Buffer.from(text));
  }

  reply(object: Record<string, unknown>): void {
    this.print(JSON.stringify(object) + "\n");
  }

  exit(code: number | null): void {
    this.events.emit("exit", code);
  }
}
