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
  amount(text: string, o?: { book?: "grow" | "save" }): void;
  release(): void;
  clear(): void;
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

export function createAtlasOrb(
  canvas: HTMLCanvasElement,
  opts?: {
    size?: number;
    state?: AtlasOrbState;
    ground?: AtlasOrbGround;
    book?: "grow" | "save" | null;
    monochrome?: boolean;
    level?: AtlasOrbLevel;
    still?: boolean;
  },
): AtlasOrb;
