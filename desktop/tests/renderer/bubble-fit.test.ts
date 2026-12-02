// A bubble the browser wrapped is as wide as its widest line; one it drew without wrapping is left
// to the browser. Pretext measures through a stand-in canvas here: every character 10px wide.
import { layout, prepare } from "@chenglou/pretext";
import { expect, it } from "vitest";
import { fittedWidth } from "../../src/renderer/app/session/bubble-fit";

class TenPixelCanvas {
  getContext() {
    return { font: "", measureText: (text: string) => ({ width: [...text].length * 10 }) };
  }
}
Object.assign(globalThis, { OffscreenCanvas: TenPixelCanvas });

const FONT = "14px 'Plus Jakarta Sans'";
const LINE_PX = 21.7;
const words = (text: string) => prepare(text, FONT, { whiteSpace: "pre-wrap" });
/** The bubble's content box as the browser drew it, `lines` lines tall. */
const drawn = (widthPx: number, lines: number) => ({
  widthPx,
  heightPx: lines * LINE_PX,
  lineHeightPx: LINE_PX,
});

it("leaves a message that fits on one line to the browser", () => {
  expect(fittedWidth(words("Call Dana"), drawn(90, 1))).toBeNull();
});

it("keeps a one-line message on one line when the browser draws it a hair narrower than Pretext", () => {
  // A bubble its words fit is as wide as the browser's line: 34 characters, 0.1px under Pretext's 340.
  expect(fittedWidth(words("what happened in the last f1 race?"), drawn(339.9, 1))).toBeNull();
});

it("keeps a long one-line message unpinned however far Pretext reads it over the browser", () => {
  const message =
    "Can you pull the renewal numbers for every account Dana owns before Friday's call";
  // 81 characters: Pretext reads 810px, the browser drew the line in 807.
  expect(fittedWidth(words(message), drawn(807, 1))).toBeNull();
});

it("narrows a message the browser wraps by less than a pixel to its widest line", () => {
  // Pretext's 340px line runs 0.5px over the room, so the browser wraps "race?" onto a second line.
  expect(fittedWidth(words("what happened in the last f1 race?"), drawn(339.5, 2))).toBe(281);
});

it("narrows a message the browser wraps though Pretext reads it as fitting", () => {
  // The room is 340.2px and Pretext reads the line at 340, but the browser broke "race?" off.
  expect(fittedWidth(words("what happened in the last f1 race?"), drawn(340.2, 2))).toBe(281);
});

it("leaves the bubble to the browser when its line height can't be read", () => {
  expect(fittedWidth(words("Call Dana"), { ...drawn(90, 1), lineHeightPx: Number.NaN })).toBeNull();
});

it("narrows a wrapped message to its widest line, keeping every line where it broke", () => {
  const message = words("aaaa bbbb cccccc");
  const width = fittedWidth(message, drawn(120, 2));
  expect(width).toBe(91);
  expect(layout(message, width ?? 0, 20).lineCount).toBe(layout(message, 120, 20).lineCount);
});

it("keeps a wrapped bubble at the width it was held to", () => {
  expect(fittedWidth(words("aaaa bbbb cccccc"), drawn(91, 2))).toBe(91);
});

it("leaves lines the user broke alone when none of them wraps", () => {
  expect(fittedWidth(words("Agenda\nPricing\nNext steps"), drawn(100, 3))).toBeNull();
});

it("leaves a message ending in a newline alone when it doesn't wrap", () => {
  expect(fittedWidth(words("Call Dana\n"), drawn(90, 1))).toBeNull();
});

it("narrows a message whose typed lines also wrap", () => {
  expect(fittedWidth(words("Hi\naaaa bbbb cccccc"), drawn(120, 3))).toBe(91);
});

it("rounds a line measured a few pixels over its line height to one line", () => {
  expect(
    fittedWidth(words("Call Dana 🎉"), { ...drawn(110, 1), heightPx: LINE_PX + 4 }),
  ).toBeNull();
});
