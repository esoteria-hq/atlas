// A click on the capsule leaves the app the user was in at the front: Electron's panel window lets
// a
// click make Atlas the active app at its mouse-up, telling main nothing, so main gives the front
// back.
import type { CapsuleAction } from "../preload/bridge";
import type { Helper } from "./helper/commands";

// macOS makes Atlas the active app 5 to 126 ms after the mouse-up, so the front is read for ~600
// ms.
const POLL_MS = 25;
const POLLS = 24;

const TAKES_THE_USER_ELSEWHERE: Record<CapsuleAction["kind"], boolean> = {
  "open-in-atlas": true,
  "open-approvals": true,
  connect: true,
  "meeting-brief": true,
  "notice-act": true,
  "seen-act": true,
  "point-start": true,
  "type-start": true,
  "type-cancel": false,
  "point-repick": true,
  "point-submit": false,
  "meeting-answer": false,
  "meeting-stop": false,
  "meeting-keep": false,
  "screen-control-stop": false,
  close: false,
  "retry-dictation": false,
  decide: false,
  copy: false,
  insert: false,
  writing: false,
  answers: false,
  height: false,
  glass: false,
  ready: false,
  reading: false,
  painted: false,
  "pointer-down": false,
  "pointer-up": false,
};

type Watch =
  | { kind: "idle" }
  | { kind: "pressed"; front: Promise<number | null> }
  | { kind: "watching"; pid: number; polls: number };

export interface CapsuleFrontPorts {
  helper: Pick<Helper, "frontmostPid" | "activate">;
  /** Atlas's own process, the one macOS makes the active app. */
  atlasPid: number;
  /** Whether one of Atlas's windows has the keyboard: Atlas in front is then the user's. */
  atlasFocused: () => boolean;
}

/** Hears the capsule's actions; after a button down and up on it over another app, gives that app
 * the front back once if Atlas became the active app with none of its windows focused. A missing
 * helper or a failed read does nothing. */
export class CapsuleFront {
  private watch: Watch = { kind: "idle" };

  constructor(private readonly ports: CapsuleFrontPorts) {}

  heard(action: CapsuleAction): void {
    if (action.kind === "pointer-down") this.pressed();
    else if (action.kind === "pointer-up") this.released();
    else if (TAKES_THE_USER_ELSEWHERE[action.kind]) this.leaving();
  }

  /** The click put something else in front on purpose (a link in the browser, Atlas's window). */
  leaving(): void {
    this.watch = { kind: "idle" };
  }

  private pressed(): void {
    this.watch = { kind: "pressed", front: this.frontPid() };
  }

  private released(): void {
    const pressed = this.watch;
    if (pressed.kind !== "pressed") return;
    void pressed.front.then((pid) => {
      if (this.watch !== pressed) return;
      if (pid === null || pid === this.ports.atlasPid) this.watch = { kind: "idle" };
      else this.poll({ kind: "watching", pid, polls: POLLS });
    });
  }

  private poll(watching: Extract<Watch, { kind: "watching" }>): void {
    this.watch = watching;
    setTimeout(() => {
      if (this.watch !== watching) return;
      void this.frontPid().then((front) => {
        if (this.watch !== watching) return;
        if (front === this.ports.atlasPid && !this.ports.atlasFocused()) {
          this.watch = { kind: "idle" };
          void this.ports.helper.activate(watching.pid);
        } else if (front === this.ports.atlasPid || front !== watching.pid || watching.polls <= 1)
          this.watch = { kind: "idle" };
        else this.poll({ ...watching, polls: watching.polls - 1 });
      });
    }, POLL_MS);
  }

  private frontPid(): Promise<number | null> {
    return this.ports.helper.frontmostPid().catch(() => null);
  }
}
