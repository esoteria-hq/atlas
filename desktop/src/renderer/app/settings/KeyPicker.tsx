// One voice key as a row of Voice and keys: its name, its key, Hold or Tap, and Change.
import { Icon } from "../../components/icon";
import { type ReactNode, useEffect, useRef, useState } from "react";
import {
  type Chord,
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
import { BigKey, LIT } from "./settings-parts";

const NAMES: Record<KeyName, string> = { dictate: "Dictate", compose: "Talk to Atlas" };
const ANCHORS: Record<KeyName, string> = { dictate: "dictate-key", compose: "compose-key" };
const MODES: [KeyMode, string][] = [
  ["hold", "Hold"],
  ["tap", "Tap"],
];
const OTHER: Record<KeyName, KeyName> = { dictate: "compose", compose: "dictate" };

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
  keyName?: string;
  listening?: boolean;
  choices: KeyChoices;
  onChoose: (next: KeyChoices) => Promise<string | null>;
  children: ReactNode;
}) {
  const [capturing, setCapturing] = useState(listening);
  const [problem, setProblem] = useState<string | null>(null);
  const current = keyOf(choices, which);
  const home = keyOf(defaultKeys(window.atlas.platform), which);
  const id = `${which}-key`;
  const holds = keysHold(window.atlas.platform);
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
      className={cn(LIT, "group flex flex-col")}
    >
      <div className="flex items-start gap-3.5 px-4 pt-4">
        <Icon name={which === "compose" ? "mic" : "pen"} className="flex-none text-ink-2" />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <h4 id={id} className="m-0 text-body font-medium text-ink">
            {NAMES[which]}
          </h4>
          <span className="text-faint text-ink-3">
            {children}
            {!holds && ` ${modeWords(which, "tap")}`}
          </span>
        </span>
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
      </div>
      <div className="flex px-4 pt-4 pb-5">
        <button
          data-raw="chip"
          type="button"
          aria-pressed={capturing}
          aria-label={capturing ? `Cancel changing ${NAMES[which]}` : `Change ${NAMES[which]} key`}
          onClick={() => {
            setCapturing(!capturing);
            setProblem(null);
          }}
          title={capturing ? undefined : "Change this key"}
          className="inline-flex min-h-[46px] items-center gap-1.5 rounded-paper text-meta font-medium text-ink transition-transform duration-[120ms] ease-paper active:translate-y-px motion-reduce:active:translate-y-0"
        >
          {capturing ? "Press keys…" : <Caps name={keyName} />}
        </button>
      </div>
      {capturing && (
        <div className="flex flex-col gap-2 border-t border-hair-2 bg-paper px-4 py-3">
          <Capture
            which={which}
            onChord={(chord) => void choose(chord)}
            onRefused={(why) => setProblem(`${why} Try another.`)}
            onCancel={() => {
              setCapturing(false);
              setProblem(null);
            }}
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            {which === "dictate" && current === "fn" && window.atlas.platform === "darwin" ? (
              <FnHint />
            ) : (
              <span />
            )}
            <div className="flex items-center gap-1.5">
              {!sameChord(current, home) && (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    void apply(
                      withKey(choices, which, home),
                      `${NAMES[which]} is now ${keyNameFor({ key: home, platform: window.atlas.platform })}.`,
                    ).then((ok) => {
                      if (ok) setCapturing(false);
                    });
                  }}
                >
                  Reset ({keyNameFor({ key: home, platform: window.atlas.platform })})
                </Button>
              )}
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setCapturing(false);
                  setProblem(null);
                }}
              >
                Cancel
              </Button>
            </div>
          </div>
        </div>
      )}
      {problem && (
        <p role="alert" className="m-0 px-4 pb-3 text-faint text-ink-2">
          {problem}
        </p>
      )}
    </section>
  );
}

/** A key's name as the caps the user will press: "Alt+Space" is two, and so is "⌥Space". */
function Caps({ name }: { name: string }) {
  const caps = name.match(/[\u2303\u2325\u21e7\u2318]|[^+\u2303\u2325\u21e7\u2318]+/g) ?? [name];
  if (caps.length === 1) return <BigKey>{name}</BigKey>;
  return (
    <>
      <span className="sr-only">{name}</span>
      <span aria-hidden="true" className="flex gap-1.5">
        {caps.map((cap, at) => (
          <BigKey key={`${at}-${cap}`}>{cap}</BigKey>
        ))}
      </span>
    </>
  );
}

/** fn on a keyboard that isn't Apple's often never reaches macOS. */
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
      className="flex gap-0.5 rounded-[6px] bg-paper-3 p-0.5 text-faint"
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
            "rounded-[6px] px-2.5 py-1",
            mode === value ? "bg-ink text-paper-2" : "text-ink-2",
          )}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

function Capture({
  which,
  onChord,
  onRefused,
  onCancel,
}: {
  which: KeyName;
  onChord: (chord: Chord) => void;
  onRefused: (why: string) => void;
  onCancel: () => void;
}) {
  const [held, setHeld] = useState<Modifier[]>([]);
  const [distinguish, setDistinguish] = useState(false);
  const area = useRef<HTMLDivElement | null>(null);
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
        {keysHold(window.atlas.platform) && "A middle or side mouse button also works. "}
        Esc keeps the current key.
      </span>
    </div>
  );
}
