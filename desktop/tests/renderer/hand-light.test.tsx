// The light under the hand: one disc of dots, in the one tile the hand is on, moved and never
// redrawn.
import { act, render } from "@testing-library/react";
import { expect, it } from "vitest";
import { onLattice, useHandLight } from "../../src/renderer/lib/hand-light";

function Tiles() {
  useHandLight();
  return (
    <>
      <div className="leaf">
        <span>One</span>
      </div>
      <div className="leaf">Two</div>
      <p>Neither</p>
    </>
  );
}

const over = async (on: Element) => {
  await act(async () => {
    on.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, clientX: 40, clientY: 30 }));
    await new Promise((done) => requestAnimationFrame(done));
  });
};

it("goes only to points the dots repeat at, and never far from the hand", () => {
  for (let x = 0; x < 40; x += 3)
    for (let y = 0; y < 40; y += 3) {
      const [a, b] = onLattice(x, y);
      // On the lattice of (2, 4) and (4, -2).
      expect(Math.abs((a + 2 * b) % 10)).toBe(0);
      expect(Math.abs((2 * a - b) % 10)).toBe(0);
      expect(Math.hypot(a - x, b - y)).toBeLessThan(3.2);
    }
});

it("is in the tile under the hand and in no other", async () => {
  const { container, getByText } = render(<Tiles />);
  expect(container.querySelector(".print")).toBeNull();
  await over(getByText("One"));
  const [first, second] = container.querySelectorAll(".leaf");
  expect(first?.querySelectorAll(".print")).toHaveLength(1);
  expect(second?.querySelector(".print")).toBeNull();
  await over(getByText("Two"));
  expect(first?.querySelector(".print:not([data-gone])")).toBeNull();
  expect(second?.querySelectorAll(".print")).toHaveLength(1);
  await over(getByText("Neither"));
  expect(container.querySelector(".print:not([data-gone])")).toBeNull();
});
