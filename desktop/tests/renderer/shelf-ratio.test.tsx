// A piece takes its own proportions once: what is drawn says them each time it is drawn, and each
// change draws it again.
import { act, renderHook } from "@testing-library/react";
import { expect, it } from "vitest";
import { useRatio } from "../../src/renderer/app/make/shelf/ShelfPiece";
import { file } from "./board-fixtures";

it("settles once on what a page says of itself, however often it says it", () => {
  const source = {
    as: "file" as const,
    kind: "document" as const,
    versions: [file("ratio-1", "Order form.pdf", "chat-m")],
  };
  let drawn = 0;
  const { result } = renderHook(() => {
    drawn += 1;
    return useRatio(source);
  });
  act(() => result.current[1](0.7727));
  expect(result.current[0]).toBeCloseTo(0.7727);
  const after = drawn;
  for (const said of [0.7727, 0.7731, 0.7722]) act(() => result.current[1](said));
  expect(drawn).toBe(after);
  expect(result.current[0]).toBeCloseTo(0.7727);
});
