// The capsule lab's stand-ins (FIX-SPEC-PILL P0): the window.atlas the capsule window reaches, as
// tests/renderer/capsule.test.tsx's openCapsule gives it, and a microphone that is a tone. No real
// device is ever asked for: mounting the capsule throws unless getUserMedia is the lab's own.
import type {
  AtlasBridge,
  CapsuleAction,
  CapsuleView,
  CueKind,
  MicCommand,
  MicEvent,
} from "../../src/preload/bridge";
import { createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { Capsule } from "../../src/renderer/app/capsule/Capsule";
import { FakeKeys } from "../renderer/fake-keys";

/** The marker on the lab's getUserMedia, which the mount checks for. */
const STAND_IN = Symbol.for("atlas.capsule-lab.getUserMedia");

/** The tone's loudness as the capsule's wave reads it (lib/level.ts: rms x 4; a sine's rms is its
 * amplitude over root 2): the gain that reads as `level`. */
export const gainFor = (level: number): number =>
  Math.max(0, Math.min(1, level)) / (4 / Math.SQRT2);

export interface LabWindow {
  /** Main's next view for the capsule. */
  show(view: CapsuleView): void;
  /** Main's command to the mic, for the lab's one take. */
  mic(command: "open" | "close" | "drop"): void;
  /** The tone's level, 0 to 1, as the wave will read it. */
  level(level: number): void;
  /** A sound main asks for (recorded, never played). */
  cue(kind: CueKind): void;
  /** What the capsule sent main, its height reports and ready aside. */
  actions(): CapsuleAction[];
  /** Every message the capsule sent main, heights included, newest last. */
  all(): (CapsuleAction | MicEvent)[];
  /** The keys the hints read, as Settings would change them. */
  keys: FakeKeys;
}

interface Installed {
  lab: LabWindow;
  /** Each message the capsule sends main, as it sends it. */
  onSent(listener: (sent: CapsuleAction | MicEvent) => void): void;
}

/** A tone through a gain into a stream: the lab's microphone. */
function toneStream(target: Window & typeof globalThis): {
  stream: () => MediaStream;
  level: (level: number) => void;
} {
  let gain: GainNode | undefined;
  let wanted = gainFor(0);
  return {
    stream: () => {
      const context = new target.AudioContext();
      const tone = context.createOscillator();
      tone.frequency.value = 220;
      const made = context.createGain();
      made.gain.value = wanted;
      gain = made;
      const out = context.createMediaStreamDestination();
      tone.connect(made).connect(out);
      tone.start();
      return out.stream;
    },
    level: (level) => {
      wanted = gainFor(level);
      if (gain) gain.gain.value = wanted;
    },
  };
}

/** Puts the stand-ins on `target`: window.atlas for the capsule window and the tone for its mic.
 * Call before mountCapsule. */
export function installLab(target: Window & typeof globalThis): Installed {
  let viewListener: (view: CapsuleView) => void = () => undefined;
  let micListener: (command: MicCommand) => void = () => undefined;
  let cueListener: (kind: CueKind) => void = () => undefined;
  const sent: (CapsuleAction | MicEvent)[] = [];
  const listeners: ((sent: CapsuleAction | MicEvent) => void)[] = [];
  const record = (message: CapsuleAction | MicEvent) => {
    sent.push(message);
    for (const listener of listeners) listener(message);
  };
  const keys = new FakeKeys();
  const tone = toneStream(target);
  let take = 0;

  const getUserMedia = Object.assign(async () => tone.stream(), { [STAND_IN]: true });
  Object.defineProperty(target.navigator, "mediaDevices", {
    configurable: true,
    value: {
      getUserMedia,
      enumerateDevices: async () => [],
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    },
  });

  const bridge = {
    platform: "darwin",
    capsule: {
      onView: (listener) => {
        viewListener = listener;
        return () => undefined;
      },
      onMic: (listener) => {
        micListener = listener;
        return () => undefined;
      },
      sendMic: (event) => record(event),
      onCue: (listener) => {
        cueListener = listener;
        return () => undefined;
      },
      act: (action) => record(action),
    },
    links: { open: () => undefined, openDriveFile: () => undefined },
    keys: keys.bridge,
  } as Partial<AtlasBridge> as AtlasBridge;
  Object.defineProperty(target, "atlas", { configurable: true, value: bridge });

  const lab: LabWindow = {
    show: (view) => viewListener(view),
    mic: (command) => {
      if (command === "open") take += 1;
      micListener({ kind: command, takeId: `lab-${take}` });
    },
    level: (level) => tone.level(level),
    cue: (kind) => cueListener(kind),
    actions: () =>
      sent.filter(
        (each): each is CapsuleAction =>
          "kind" in each &&
          !("takeId" in each) &&
          !["height", "ready", "pointer-down", "pointer-up"].includes(each.kind),
      ),
    all: () => [...sent],
    keys,
  };
  return { lab, onSent: (listener) => listeners.push(listener) };
}

/** Whether `target`'s getUserMedia is the lab's tone, not the browser's own. */
export function standInInstalled(target: Window): boolean {
  const media = target.navigator.mediaDevices as MediaDevices | undefined;
  const getUserMedia = media?.getUserMedia as
    (MediaDevices["getUserMedia"] & { [STAND_IN]?: boolean }) | undefined;
  return getUserMedia?.[STAND_IN] === true;
}

/** Refuses to go on with the browser's own microphone in reach. */
export function assertNoRealMicrophone(target: Window): void {
  if (!standInInstalled(target))
    throw new Error("the capsule lab mounts only over its own getUserMedia: installLab first");
}

/** Mounts the real capsule in `root`, only over the lab's own getUserMedia. */
export function mountCapsule(target: Window, root: HTMLElement): Root {
  assertNoRealMicrophone(target);
  const mounted = createRoot(root);
  mounted.render(createElement(Capsule));
  return mounted;
}
