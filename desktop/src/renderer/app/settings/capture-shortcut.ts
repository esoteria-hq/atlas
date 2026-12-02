// One complete gesture in the shortcut picker, including modifier-only and mouse presses.
import {
  chordOf,
  heldModifiers,
  physicalModifiers,
  unbound,
  type Chord,
  type Modifier,
} from "../../../shared/keys";

interface CapturePorts {
  distinguish: boolean;
  inside(target: Node | null): boolean;
  onChord(chord: Chord): void;
  onRefused(why: string): void;
  onCancel(): void;
  onHeld(modifiers: Modifier[]): void;
}
export class ShortcutCapture {
  private readonly pressed = new Set<string>();
  private submitted = false;
  constructor(private readonly ports: CapturePorts) {}

  key = (event: KeyboardEvent): void => {
    if (
      event.target instanceof HTMLInputElement &&
      event.target.type === "checkbox" &&
      event.code === "Space"
    )
      return;
    event.preventDefault();
    event.stopPropagation();
    if (event.key === "Escape") return this.ports.onCancel();
    const before = this.modifiers();
    if (event.type === "keyup") {
      const modifier = this.pressed.delete(event.code);
      if (modifier && before.length && !this.submitted) {
        this.submitted = true;
        const unknown = heldModifiers(event).some(
          (group) =>
            !before.some((modifier) => modifier === group || modifier.startsWith(`${group}_`)),
        );
        if (unknown)
          this.ports.onRefused("Release all modifiers, then press the complete combination again.");
        else this.ports.onChord({ kind: "modifiers", modifiers: before });
      }
      if (!this.pressed.size) this.submitted = false;
      this.ports.onHeld(this.modifiers());
      return;
    }
    if (event.repeat || this.submitted) return;
    if (/^(Control|Alt|Shift|Meta)(Left|Right)$/.test(event.code)) this.pressed.add(event.code);
    const sides = this.modifiers();
    const chord = chordOf(event);
    if (chord) {
      this.submitted = true;
      const observed = new Set(sides.map((side) => side.split("_")[0]));
      const unknown = chord.modifiers.filter((group) => !observed.has(group));
      if (this.ports.distinguish && unknown.length)
        this.ports.onRefused("Release all modifiers, then press the complete combination again.");
      else
        this.ports.onChord({
          ...chord,
          modifiers: this.ports.distinguish ? sides : chord.modifiers,
        });
    } else {
      const why = unbound(event.code);
      if (why) this.ports.onRefused(why);
      else this.ports.onHeld(sides.length ? sides : heldModifiers(event));
    }
  };

  pointer = (event: PointerEvent): void => {
    if (event.button === 1 || (event.button >= 3 && event.button <= 7)) {
      event.preventDefault();
      event.stopPropagation();
      const button = event.button === 1 ? 2 : event.button;
      if (
        button === 2 ||
        button === 3 ||
        button === 4 ||
        button === 5 ||
        button === 6 ||
        button === 7
      ) {
        this.submitted = true;
        const modifiers = this.ports.distinguish ? this.modifiers() : heldModifiers(event);
        const unknown = heldModifiers(event).some(
          (group) =>
            !modifiers.some((modifier) => modifier === group || modifier.startsWith(`${group}_`)),
        );
        if (unknown)
          this.ports.onRefused("Release all modifiers, then press the complete combination again.");
        else this.ports.onChord({ kind: "mouse", button, modifiers });
      }
      return;
    }
    if (!this.ports.inside(event.target instanceof Node ? event.target : null))
      this.ports.onCancel();
  };

  private modifiers(): Modifier[] {
    return physicalModifiers({ codes: this.pressed, distinguish: this.ports.distinguish });
  }
}
