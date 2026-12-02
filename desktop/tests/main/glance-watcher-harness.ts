// The fake helper and the windows it shows, shared by the Glance watcher's tests.
import type { HelperRequest } from "../../src/main/helper/client";
import type { HelperReply } from "../../src/main/helper/protocol";

export const ATLAS_PID = 99;

export const page = (over: Record<string, unknown> = {}): HelperReply => ({
  ok: true,
  app: "Dia",
  pid: 41,
  bundle_id: "company.thebrowser.dia",
  title: "Pricing",
  url: "https://acme.com/pricing",
  text: "Acme pricing starts at ten dollars a seat",
  truncated: false,
  ...over,
});

/** A Mac app's window, which has no page address. */
export const mac = (app: string, bundleId: string | null, title: string): HelperReply => ({
  ok: true,
  app,
  pid: 41,
  ...(bundleId === null ? {} : { bundle_id: bundleId }),
  title,
  text: "Findymail: your API use agreement is ready to sign",
  truncated: false,
});

/** A helper whose front window is `front`, and whose Accessibility switch is `accessible`. */
export class FakeHelper {
  requests: HelperRequest[] = [];
  accessible = true;
  front: HelperReply = page();
  /** While set, `window-text` waits for `answer()`. */
  private held: ((reply: HelperReply) => void) | null = null;
  holding = false;

  async request(request: HelperRequest): Promise<HelperReply> {
    this.requests.push(request);
    if (request.cmd === "watch-focus")
      return this.accessible || request["on"] === false
        ? { ok: true }
        : { ok: false, error: "accessibility_denied" };
    if (request.cmd !== "window-text") return { ok: false, error: "unknown_command" };
    if (!this.accessible) return { ok: false, error: "accessibility_denied" };
    if (this.holding) return new Promise((resolve) => (this.held = resolve));
    return this.front;
  }

  answer(): void {
    this.held?.(this.front);
    this.held = null;
  }

  reads(): number {
    return this.requests.filter((request) => request.cmd === "window-text").length;
  }

  focusWatch(): unknown[] {
    return this.requests.filter((request) => request.cmd === "watch-focus").map((r) => r["on"]);
  }
}
