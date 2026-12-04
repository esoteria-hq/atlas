// One voice key as a row of Voice and keys: its name and what it does, its key, Hold or Tap (where
// a key can be held: on Linux the row says it is tapped), and Change, which listens for a
// keyboard, modifier-only or mouse binding under the row.
import { type ReactNode, useEffect, useRef, useState } from "react";
import {
  type Chord,
  type DictateKey,
  defaultKeys,
  keyNameFor,
  keysHold,
  type KeyChoices,
  type KeyMode,
  type KeyName,
  type Modifier,
  keyOf,
  modeOf,
  refusal,
  sameChord,
  withKey,
  withMode,
} from "../../../shared/keys";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { ShortcutCapture } from "./capture-shortcut";
import { BigKey } from "./settings-parts";

const NAMES: Record<KeyName, string> = { dictate: "Dictate", compose: "Talk to Atlas" };
// Each key's row in the app map (`atlas/ui_map.json`).
const ANCHORS: Record<KeyName, string> = { dictate: "dictate-key", compose: "compose-key" };
const MODES: [KeyMode, string][] = [
  ["hold", "Hold"],
  ["tap", "Tap"],
];
const OTHER: Record<KeyName, KeyName> = { dictate: "compose", compose: "dictate" };

/** How the key is pressed, in a sentence. */
export const modeWords = (which: KeyName, mode: KeyMode): string =>
  mode === "tap"
    ? "Tap anywhere to start, and tap again to stop."
    : which === "dictate"
      ? "Hold anywhere, or tap to start and tap again to stop."
      : "Hold and ask, or tap to start and tap again to stop.";

export function KeyPicker({
  which,
  choices,
  keyName = keyNameFor({ key: keyOf(choices, which), platform: window.atlas.platform }),
  onChoose,
  listening = false,
  children,
}: {
  which: KeyName;
  /** The key as it is pressed now, where that isn't the one chosen (Dictate's backup on Linux). */
  keyName?: string;
  /** Opens listening for a new chord: a Settings notice asked for another key. */
  listening?: boolean;
  choices: KeyChoices;
  /** Resolves null once main took them, else why not. */
  onChoose: (next: KeyChoices) => Promise<string | null>;
  /** What the key does. */
  children: ReactNode;
}) {
  const [capturing, setCapturing] = useState(listening);
  const [problem, setProblem] = useState<string | null>(null);
  const current = keyOf(choices, which);
  const home = keyOf(defaultKeys(window.atlas.platform), which);
  const id = `${which}-key`;
  const holds = keysHold(window.atlas.platform);
  /** True once main took `next`; else its words stay on the card. */
  const apply = async (next: KeyChoices, said: string) => {
    const why = await onChoose(next);
    setProblem(why);
    if (!why) toast(said);
    return why === null;
  };
  const choose = async (chord: Chord) => {
    const why = refusal({
      chord: chord,
      which: which,
      other: keyOf(choices, OTHER[which]),
      platform: window.atlas.platform,
    });
    if (why) setProblem(`${why} Try another.`);
    else if (
      await apply(
        withKey(choices, which, chord),
        `${NAMES[which]} is now ${keyNameFor({ key: chord, platform: window.atlas.platform })}.`,
      )
    )
      setCapturing(false);
  };

  return (
    <section
      aria-labelledby={id}
      data-ui-anchor={ANCHORS[which]}
      className="flex flex-col gap-2.5 px-5 py-3"
    >
      <div className="flex flex-wrap items-center gap-x-3.5 gap-y-2">
        <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
          <h4 id={id} className="m-0 text-body font-medium text-ink">
            {NAMES[which]}
          </h4>
          <span className="text-faint text-ink-3">
            {children}
            {!holds && ` ${modeWords(which, "tap")}`}
          </span>
        </span>
        {!capturing && <kbd className="kc">{keyName}</kbd>}
        {holds && (
          <ModeChoice
            which={which}
            mode={modeOf(choices, which)}
            onMode={(mode) =>
              void apply(
                withMode(choices, which, mode),
                `${NAMES[which]}: ${modeWords(which, mode)}`,
              )
            }
          />
        )}
        <KeyActions
          capturing={capturing}
          current={current}
          home={home}
          onChange={() => setCapturing(!capturing)}
          onReset={() =>
            void apply(
              withKey(choices, which, home),
              `${NAMES[which]} is now ${keyNameFor({ key: home, platform: window.atlas.platform })}.`,
            )
          }
        />
      </div>
      {capturing && (
        <Capture
          which={which}
          onChord={(chord) => void choose(chord)}
          onRefused={(why) => setProblem(`${why} Try another.`)}
          onCancel={() => {
            setCapturing(false);
            setProblem(null);
          }}
        />
      )}
      {capturing &&
        which === "dictate" &&
        current === "fn" &&
        window.atlas.platform === "darwin" && <FnHint />}
      {problem && (
        <p role="alert" className="m-0 text-faint text-ink-2">
          {problem}
        </p>
      )}
    </section>
  );
}

function KeyActions({
  capturing,
  current,
  home,
  onChange,
  onReset,
}: {
  capturing: boolean;
  current: DictateKey;
  home: DictateKey;
  onChange(): void;
  onReset(): void;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      <Button size="sm" onClick={onChange}>
        {capturing ? "Cancel" : "Change"}
      </Button>
      {!capturing && !sameChord(current, home) && (
        <Button size="sm" variant="ghost" onClick={onReset}>
          Use {keyNameFor({ key: home, platform: window.atlas.platform })}
        </Button>
      )}
    </div>
  );
}

/** fn on a keyboard that isn't Apple's often never reaches macOS (old Atlas ADR-1074). */
function FnHint() {
  return (
    <p className="m-0 text-faint text-ink-3">
      On an external keyboard, fn may never reach the Mac. If Dictate does nothing there, change the
      key.
    </p>
  );
}

function ModeChoice({
  which,
  mode,
  onMode,
}: {
  which: KeyName;
  mode: KeyMode;
  onMode: (mode: KeyMode) => void;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={`How ${NAMES[which]} is pressed`}
      aria-describedby={`${which}-mode-help`}
      className="flex gap-0.5 rounded-full bg-paper-3 p-0.5 text-faint"
    >
      <span id={`${which}-mode-help`} className="sr-only">
        {modeWords(which, mode)}
      </span>
      {MODES.map(([value, label]) => (
        <button
          key={value}
          type="button"
          role="radio"
          aria-checked={mode === value}
          onClick={() => mode !== value && onMode(value)}
          className={cn(
            "rounded-full px-2.5 py-1",
            mode === value ? "bg-paper-2 text-ink shadow-(--shadow-sheet)" : "text-ink-2",
          )}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

/** Listening for the new chord: the modifiers held show as they go down. */
function Capture({
  which,
  onChord,
  onRefused,
  onCancel,
}: {
  which: KeyName;
  onChord: (chord: Chord) => void;
  /** A key Atlas doesn't bind, in words. */
  onRefused: (why: string) => void;
  onCancel: () => void;
}) {
  const [held, setHeld] = useState<Modifier[]>([]);
  const [distinguish, setDistinguish] = useState(false);
  const area = useRef<HTMLDivElement | null>(null);
  // The picker's latest handlers, so listening starts once, however often it draws.
  const handlers = useRef({ onChord, onRefused, onCancel });
  useEffect(() => {
    handlers.current = { onChord, onRefused, onCancel };
  });
  useEffect(() => {
    const cancel = () => handlers.current.onCancel();
    window.atlas.keys.capture(true);
    const capture = new ShortcutCapture({
      distinguish,
      inside: (target) => area.current?.closest("section")?.contains(target) ?? false,
      onChord: (chord) => handlers.current.onChord(chord),
      onRefused: (why) => handlers.current.onRefused(why),
      onCancel: cancel,
      onHeld: setHeld,
    });
    window.addEventListener("keydown", capture.key, { capture: true });
    window.addEventListener("keyup", capture.key, { capture: true });
    window.addEventListener("pointerdown", capture.pointer, { capture: true });
    window.addEventListener("blur", cancel);
    return () => {
      window.removeEventListener("keydown", capture.key, { capture: true });
      window.removeEventListener("keyup", capture.key, { capture: true });
      window.removeEventListener("pointerdown", capture.pointer, { capture: true });
      window.removeEventListener("blur", cancel);
      window.atlas.keys.capture(false);
    };
  }, [distinguish]);
  return (
    <div ref={area} role="status" className="flex min-h-[52px] flex-wrap items-center gap-2">
      {held.length > 0 && (
        <BigKey>
          {keyNameFor({
            key: { kind: "modifiers", modifiers: held },
            platform: window.atlas.platform,
          })}
        </BigKey>
      )}
      <span className="text-meta text-ink-2">
        {held.length
          ? "Release to use these modifiers, or press another key"
          : `Press the new ${NAMES[which]} keys`}
      </span>
      <label className="text-faint text-ink-3">
        <input
          type="checkbox"
          checked={distinguish}
          onChange={(event) => setDistinguish(event.target.checked)}
        />{" "}
        Distinguish left and right modifiers
      </label>
      <span className="text-faint text-ink-3">
        {/* A mouse button is heard by the keyboard helper, which Linux has none of (`keysHold`). */}
        {keysHold(window.atlas.platform) && "A middle or side mouse button also works. "}
        Esc keeps the current key.
      </span>
    </div>
  );
}
