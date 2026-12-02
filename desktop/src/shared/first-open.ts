// The engine client's hold on its way to a start's first socket: a read or press made meanwhile
// waits for it, however many dials that takes (a window's pages read as they open, and the
// website's first sockets are often turned away while the server sets the user's Atlas up or
// restarts its engine), and is sent once it opens or refused once it can't.
import { NotSentError } from "./engine-answers";

/** How long a start waits for its first socket before a request made meanwhile is refused: long
 * enough for the few dials again a server turning the first ones away takes (setting the user's
 * Atlas up, its engine restarting). */
export const FIRST_OPEN_MS = 10_000;

/** A request waiting for the first socket, told whether it opened; a `press` is the user's intent
 * (`EngineClient.command`), which the window says it waits on at once (`pressHeld`). */
interface Held {
  go: (opened: boolean) => void;
  press: boolean;
}

/** A start on its way to its first socket: what waits for it, and the timer that gives up. */
interface Opening {
  held: Set<Held>;
  giveUp: ReturnType<typeof setTimeout>;
}

/**
 * Holds from `begin()` (a start) until `end()`: the first socket opened, or it can't (the client
 * closed or isn't set up, `FIRST_OPEN_MS` passed, the user signed out). Before and after, a
 * request made while not open is refused at once.
 */
export class FirstOpen {
  private opening: Opening | null = null;
  private readonly listeners = new Set<(held: boolean) => void>();

  begin(): void {
    this.opening = { held: new Set(), giveUp: setTimeout(() => this.end(false), FIRST_OPEN_MS) };
  }

  /** The way to the first socket is over: each request held on it is sent, or refused. */
  end(opened: boolean): void {
    const opening = this.opening;
    if (!opening) return;
    this.opening = null;
    clearTimeout(opening.giveUp);
    const pressed = [...opening.held].some(({ press }) => press);
    for (const { go } of opening.held) go(opened);
    if (pressed) this.told();
  }

  /** Once the first socket opens; refused (`NotSentError`) when it can't, when the client isn't
   * on its way to one, or when `cancel` aborts while it waits (the user's Cancel). */
  wait(press: boolean, cancel?: AbortSignal): Promise<void> {
    const opening = this.opening;
    if (!opening || cancel?.aborted) return Promise.reject(new NotSentError());
    return new Promise((open, refused) => {
      const held: Held = {
        go: (opened) => {
          cancel?.removeEventListener("abort", cancelled);
          if (opened) open();
          else refused(new NotSentError());
        },
        press,
      };
      const cancelled = () => {
        const pressed = this.pressHeld;
        opening.held.delete(held);
        if (this.pressHeld !== pressed) this.told();
        refused(new NotSentError());
      };
      cancel?.addEventListener("abort", cancelled, { once: true });
      const pressed = this.pressHeld;
      opening.held.add(held);
      if (this.pressHeld !== pressed) this.told();
    });
  }

  /** Whether a press the user made waits for the first socket now. */
  get pressHeld(): boolean {
    return [...(this.opening?.held ?? [])].some(({ press }) => press);
  }

  /** Told each time `pressHeld` changes. */
  onPressHeld(listener: (held: boolean) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private told(): void {
    const held = this.pressHeld;
    for (const listener of [...this.listeners]) listener(held);
  }
}
