// The recording's shape comes from the times its transcript carries, and is not drawn without them.
import { expect, it } from "vitest";
import { shapeOf } from "../../src/renderer/app/meeting/recording-shape";

const line = (atSec: number | null, speaker: string | null) => ({ atSec, speaker, text: "Words." });

it("gives each voice its stretches and its share, whoever spoke most first", () => {
  const shape = shapeOf([line(0, "You"), line(20, "Priya Shah"), line(80, "You")], 100);
  expect(shape).toEqual([
    { name: "Priya Shah", share: 60, stretches: [{ turn: 1, left: 20, width: 60 }] },
    {
      name: "You",
      share: 40,
      stretches: [
        { turn: 0, left: 0, width: 20 },
        { turn: 2, left: 80, width: 20 },
      ],
    },
  ]);
});

it("reads a long silence as a pause, not as whoever spoke before it", () => {
  const [first] = shapeOf([line(0, "You"), line(1000, "You")], 1010) ?? [];
  expect(first?.stretches[0]?.width).toBeCloseTo((90 / 1010) * 100);
});

it("draws nothing from lines with no times or no speakers", () => {
  expect(shapeOf([], 60)).toBeNull();
  expect(shapeOf([line(null, "You"), line(null, "Priya Shah")], 60)).toBeNull();
  expect(shapeOf([line(3, "You")], 60)).toBeNull();
  expect(shapeOf([line(3, null), line(9, null)], 60)).toBeNull();
});
