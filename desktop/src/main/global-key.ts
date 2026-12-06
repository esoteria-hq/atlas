// One key taken from every other app (Esc, Tab) while some part of Atlas needs it: the part that
// armed it last gets each press.
export interface Shortcuts {
  register(accelerator: string, callback: () => void): boolean;
  unregister(accelerator: string): void;
}

export interface KeyPort {
  arm(onPress: () => void): void;
  disarm(): void;
}

export class GlobalKey {
  private holders: { owner: symbol; onPress: () => void }[] = [];
  private registered = false;
  /** How many of Atlas's native menus are open: the key goes back to the apps meanwhile. */
  private suspended = 0;

  constructor(
    private readonly accelerator: string,
    private readonly shortcuts: Shortcuts,
  ) {}

  /** A part of Atlas's hold on the key: arming again replaces its own handler. */
  port(): KeyPort {
    const owner = Symbol(this.accelerator);
    return {
      arm: (onPress) => {
        this.release(owner);
        this.holders.push({ owner, onPress });
        this.sync();
      },
      disarm: () => {
        this.release(owner);
        this.sync();
      },
    };
  }

  /** A native menu opened: the key goes back to the apps until every menu has closed, since a press
   * reaching Electron through a menu's event loop after Atlas let go of the key aborts the app. */
  suspend(): void {
    this.suspended++;
    this.sync();
  }

  /** A menu closed: held again if some part of Atlas still holds it and no menu is open. */
  resume(): void {
    this.suspended = Math.max(0, this.suspended - 1);
    this.sync();
  }

  private sync(): void {
    const wanted = this.holders.length > 0 && this.suspended === 0;
    if (wanted === this.registered) return;
    this.registered = wanted;
    if (wanted) this.shortcuts.register(this.accelerator, () => this.holders.at(-1)?.onPress());
    else this.shortcuts.unregister(this.accelerator);
  }

  private release(owner: symbol): void {
    this.holders = this.holders.filter((holder) => holder.owner !== owner);
  }
}
