// A switch: a tick in a slot, the tick of the clock's own rule. Off, it stands to the left in a
// paper slot; on, to the right in an ink one, which shows its sky under the hand (switch.css).
import "./switch.css";

export function Switch({
  on,
  onFlip,
  label,
  disabled = false,
}: {
  on: boolean;
  onFlip: () => void;
  /** What it switches, said in full. */
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={onFlip}
      className="slot"
    >
      <s />
      <i />
    </button>
  );
}
