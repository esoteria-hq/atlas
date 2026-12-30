// Types for the orb engine in atlas-orb.js.
export type AtlasOrbState =
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "working"
  | "held"
  | "recording"
  | "alerting"
  | "muted"
  | "overnight"
  | "verifying"
  | "undo"
  | "done";
/** How long settle() eases the light to rest, and how long a new state blends in. */
export const SETTLE_MS: number;
export const BLEND_MS: number;
type AtlasOrbGround = "paper" | "ink" | "void" | "white";
export interface AtlasOrb {
  setState(s: AtlasOrbState): void;
  state(): AtlasOrbState;
  setBook(b: "grow" | "save" | null): void;
  setVoice(frame: { readonly level: number } | null): void;
  setGround(g: AtlasOrbGround): void;
  /** Called as each frame is drawn, with the orb's own time: what moves with it moves in it. */
  onFrame(run: ((time: number) => void) | null): void;
  /** Turned by a hand, in radians: across, and over. It runs out and rights itself. */
  roll(across: number, over?: number): void;
  /** Lit from a side of it (x right, y up, each -1 to 1); null for its own light. */
  lit(x: number | null, y?: number): void;
  amount(text: string, o?: { book?: "grow" | "save" }): void;
  release(): void;
  clear(): void;
  /** Its state, its own clock in seconds and how far it has turned. */
  handoff(): { state: AtlasOrbState; t: number; yaw: number };
  resize(s?: number): void;
  pause(): void;
  resume(): void;
  /** Ease the light to rest over `ms` (default SETTLE_MS), then stop. resume() moves it again at
   * once. */
  settle(ms?: number): void;
  dispose(): void;
  appear(): void;
  vanish(): void;
}
type AtlasOrbLevel = "full" | "small";
/** Atlas as a bead of dark glass, the same in the app and in the capsule. */
const BEAD: Readonly<{ ground: AtlasOrbGround; level: AtlasOrbLevel; sheen: number }>;

export function createAtlasOrb(
  canvas: HTMLCanvasElement,
  opts?: {
    size?: number;
    state?: AtlasOrbState;
    ground?: AtlasOrbGround;
    book?: "grow" | "save" | null;
    monochrome?: boolean;
    level?: AtlasOrbLevel;
    /** How many dots, in place of the level's own. */
    count?: number;
    /** On a dark ground, how much of the spectrum lies across it, 0 to 1. */
    sheen?: number;
    still?: boolean;
  },
): AtlasOrb;
