// window.atlas.codePty: interactive PTY terminal sessions for Atlas Code's workspace pane.
// Main answers in main/code-pty/index.ts.
import { edge, event, invoke, send } from "../edge";

export interface CodePtyCreateParams {
  cwd: string;
  cols: number;
  rows: number;
}

export type CodePtyCreateResult =
  | { ok: true; ptyId: string; pid: number; cwd: string; shell: string }
  | { ok: false; error: string };

export interface CodePtyDataEvent {
  ptyId: string;
  data: string;
}

export interface CodePtyExitEvent {
  ptyId: string;
  exitCode: number | null;
  signal: number | null;
}

export interface CodePtyBridge {
  create(params: CodePtyCreateParams): Promise<CodePtyCreateResult>;
  write(ptyId: string, data: string): void;
  resize(ptyId: string, cols: number, rows: number): void;
  kill(ptyId: string): Promise<void>;
  onData(listener: (event: CodePtyDataEvent) => void): () => void;
  onExit(listener: (event: CodePtyExitEvent) => void): () => void;
}

declare module "../bridge" {
  interface AtlasBridge {
    /** Embedded interactive PTY terminal sessions for Atlas Code; absent in web builds. */
    codePty?: CodePtyBridge;
  }
}

export const codePtyEdge = edge("codePty", {
  create: invoke("atlas:code-pty-create", 1),
  write: send("atlas:code-pty-write", 2),
  resize: send("atlas:code-pty-resize", 3),
  kill: invoke("atlas:code-pty-kill", 1),
  onData: event("atlas:code-pty-data"),
  onExit: event("atlas:code-pty-exit"),
});
