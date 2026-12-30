// The arrows on an area's lane go by where things stand: down a column, across to what is level.
import { expect, it } from "vitest";
import { rowTowards } from "../../src/renderer/app/work/lane-keys";

function row(name: string, left: number, top: number) {
  const made = document.createElement("button");
  made.textContent = name;
  made.getBoundingClientRect = () => new DOMRect(left, top, 200, 40);
  return made;
}

// Two columns of starts, then a deals board whose rows stand at other heights.
const ROWS = [
  row("a1", 0, 0),
  row("a2", 0, 50),
  row("a3", 0, 100),
  row("b1", 240, 0),
  row("b2", 240, 50),
  row("c1", 500, 10),
  row("c2", 500, 110),
];
const from = (name: string) => ROWS.find((one) => one.textContent === name) as HTMLElement;
const goes = (name: string, key: string) => rowTowards(key, from(name), ROWS)?.textContent;

it("goes up and down its own column, and stops at its ends", () => {
  expect(goes("a1", "ArrowDown")).toBe("a2");
  expect(goes("c1", "ArrowDown")).toBe("c2");
  expect(goes("a3", "ArrowUp")).toBe("a2");
  expect(rowTowards("ArrowDown", from("b2"), ROWS)).toBeNull();
});

it("goes across to the next column, to whatever is level", () => {
  expect(goes("a3", "ArrowRight")).toBe("b2");
  expect(goes("b2", "ArrowRight")).toBe("c1");
  expect(goes("c2", "ArrowLeft")).toBe("b2");
  expect(rowTowards("ArrowLeft", from("a1"), ROWS)).toBeNull();
});

it("leaves any other key, and a lane nothing can be measured on", () => {
  expect(rowTowards("Enter", from("a1"), ROWS)).toBeUndefined();
  expect(rowTowards("ArrowDown", document.createElement("button"), ROWS)).toBeUndefined();
});
