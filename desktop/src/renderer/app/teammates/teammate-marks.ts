// Ten marks for teammates, drawn in the orb's own material: dots of ink. Atlas's is the orb at
// rest in miniature; the others are its cousins, one figure each, told apart by shape and never by
// colour, since colour in Atlas means money. Each is kept under the colour id teammates were first
// stored with, so every teammate has kept a mark of their own.

/** One dot: its place from the middle of a 24 unit disc, and its radius. */
type Dot = readonly [x: number, y: number, r: number];

const ring = (n: number, from: number, r: number | ((i: number) => number), turn = 0): Dot[] =>
  Array.from({ length: n }, (_, i) => {
    const at = (turn + i / n) * 2 * Math.PI - Math.PI / 2;
    return [from * Math.cos(at), from * Math.sin(at), typeof r === "number" ? r : r(i)];
  });

/** The orb's own layout: each dot a golden angle on from the last. */
const seed: Dot[] = Array.from({ length: 19 }, (_, i) => {
  const from = 8.6 * Math.sqrt((i + 0.5) / 19);
  const at = i * 2.39996 - 1.2;
  return [from * Math.cos(at), from * Math.sin(at), 1.3];
});

const diamond: Dot[] = [-1, 0, 1].flatMap((x) =>
  [-1, 0, 1].map((y): Dot => [(x - y) * 4, (x + y) * 4, 1.75]),
);

const moon: Dot[] = [-2, -1, 0, 1, 2].flatMap((x) =>
  [-2, -1, 0, 1, 2]
    .filter((y) => Math.hypot(x, y) < 2.3)
    .map((y): Dot => [x * 3.9, y * 3.9, 0.6 + (x + 2) * 0.3]),
);

export const TEAMMATE_MARKS = [
  { id: "graphite", label: "Seed", dots: seed },
  { id: "cobalt", label: "Bloom", dots: [[0, 0, 2.6], ...ring(6, 6.6, 2.1)] },
  { id: "sky", label: "Halo", dots: ring(10, 7.4, 1.75) },
  { id: "teal", label: "Triad", dots: [...ring(3, 4.7, 3.1), ...ring(3, 8, 1.3, 1 / 6)] },
  { id: "emerald", label: "Clover", dots: ring(4, 5.5, 3.2, 1 / 8) },
  { id: "amber", label: "Comet", dots: ring(9, 7, (i) => 0.7 + i * 0.2) },
  { id: "orange", label: "Crown", dots: [...ring(5, 3.4, 1.6, 0.1), ...ring(5, 8, 1.9)] },
  { id: "crimson", label: "Diamond", dots: diamond },
  { id: "orchid", label: "Moon", dots: moon },
  { id: "violet", label: "Orbit", dots: [[0, 0, 3.6], ...ring(12, 8.4, 1.05)] },
] as const satisfies readonly { id: string; label: string; dots: readonly Dot[] }[];

export type TeammateMarkId = (typeof TEAMMATE_MARKS)[number]["id"];

/** Colour words a template or a chat may have stored, each for the mark it now stands for. */
const ALSO: Readonly<Record<string, TeammateMarkId>> = {
  ink: "graphite",
  slate: "graphite",
  gray: "graphite",
  black: "graphite",
  blue: "cobalt",
  cyan: "sky",
  green: "emerald",
  yellow: "amber",
  brown: "amber",
  red: "crimson",
  rose: "crimson",
  coral: "crimson",
  magenta: "orchid",
};

export const markOf = (stored?: string | null): TeammateMarkId =>
  TEAMMATE_MARKS.find((mark) => mark.id === stored)?.id ?? ALSO[stored ?? ""] ?? "graphite";

/** The first mark nobody on the team wears, for the next one to join. */
export function freeMark(worn: readonly (string | null | undefined)[]): TeammateMarkId {
  const taken = new Set(worn.map((stored) => markOf(stored)));
  return TEAMMATE_MARKS.find((mark) => !taken.has(mark.id))?.id ?? "cobalt";
}
