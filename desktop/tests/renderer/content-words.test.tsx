// R133: a line Atlas writes as one string marks the meetings' names and clock times in it as the
// user's content (`data-content`), and leaves its own words unmarked.
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { withContent } from "../../src/renderer/components/content-words";

it("marks the names it is given and every clock time, nothing else", () => {
  const { container } = render(
    <p>
      {withContent("Globex renewal call at 2:30 pm today. The brief is ready.", [
        "Globex renewal call",
      ])}
    </p>,
  );
  expect([...container.querySelectorAll("[data-content]")].map((e) => e.textContent)).toEqual([
    "Globex renewal call",
    "2:30 pm",
  ]);
  expect(container.textContent).toBe("Globex renewal call at 2:30 pm today. The brief is ready.");
});

it("marks a meeting's day as its time too", () => {
  const { container } = render(
    <p>{withContent("Acme pilot sync, on Fri Nov 13 at 10:00.", ["Acme pilot sync"])}</p>,
  );
  expect([...container.querySelectorAll("[data-content]")].map((e) => e.textContent)).toEqual([
    "Acme pilot sync",
    "Fri Nov 13",
    "10:00",
  ]);
});

it("leaves a line with no content as plain words", () => {
  expect(withContent("Nothing else on today.", ["Acme"])).toBe("Nothing else on today.");
});
