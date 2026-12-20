// The engine client's hold on its way to a start's first socket: a read or press made meanwhile
// waits for it, and is sent once it opens or refused once it can't.
import { NotSentError } from "./engine-answers";

/** How long a start waits for its first socket before a request made meanwhile is refused. */
export const FIRST_OPEN_MS = 10_000;

interface Held {
  go: (opened: boolean) => void;
  press: boolean;
}

interface Opening {
  held: Set<Held>;
  giveUp: ReturnType<typeof setTimeout> | null;
}

/**
 * Holds from `hold()` or `begin()` until `end()`: the first socket opened, or it can't (the client
 * closed or isn't set up, `FIRST_OPEN_MS` passed after `begin()`, the user signed out). Before and
 * after, a request made while not open is refused at once.
 */
export class FirstOpen {
  private opening: Opening | null = null;
  private readonly listeners = new Set<(held: boolean) => void>();

  /** Hold requests without arming `FIRST_OPEN_MS` while startup defers opening the first socket. */
  hold(): void {
    if (this.opening) return;
    this.opening = { held: new Set(), giveUp: null };
  }

  begin(): void {
    const giveUp = setTimeout(() => this.end(false), FIRST_OPEN_MS);
    if (this.opening) {
      if (this.opening.giveUp !== null) clearTimeout(this.opening.giveUp);
      this.opening.giveUp = giveUp;
      return;
    }
    this.opening = { held: new Set(), giveUp };
  }

  /** The way to the first socket is over: each request held on it is sent, or refused. */
  end(opened: boolean): void {
    const opening = this.opening;
    if (!opening) return;
    this.opening = null;
    if (opening.giveUp !== null) clearTimeout(opening.giveUp);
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

  onPressHeld(listener: (held: boolean) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private told(): void {
    const held = this.pressHeld;
    for (const listener of [...this.listeners]) listener(held);
  }
}
