// How many chips fit whole on a line: measured again when new chips take the old ones' place, even
// as many of them (the Say row's fresh suggestions on a Rolodex page, ESO-483).
import { render, screen } from "@testing-library/react";
import { type RefObject, useRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useFitting, useMeasuredFitting } from "../../src/renderer/lib/use-fitting";

/** A line 300 px wide; each chip 10 px a letter, laid end to end. */
function fakeLine() {
  const before = (el: HTMLElement) => {
    const all = [
      ...(el.parentElement?.querySelectorAll<HTMLElement>(":scope > [data-chip]") ?? []),
    ];
    return all.slice(0, all.indexOf(el)).reduce((sum, one) => sum + width(one), 0);
  };
  const width = (el: HTMLElement) => (el.textContent ?? "").length * 10;
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    return this.dataset.line === undefined ? 0 : 300;
  });
  vi.spyOn(HTMLElement.prototype, "offsetLeft", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    return this.dataset.chip === undefined ? 0 : before(this);
  });
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    return this.dataset.chip === undefined ? 0 : width(this);
  });
}

function Chips({
  labels,
  fit,
  line,
}: {
  labels: readonly string[];
  fit: number | null;
  line: RefObject<HTMLDivElement | null>;
}) {
  return (
    <div>
      <output>{String(fit)}</output>
      <div ref={line} data-line="">
        {labels.map((label) => (
          <span key={label} data-chip="">
            {label}
          </span>
        ))}
      </div>
    </div>
  );
}

function MeasuredLine({ labels }: { labels: readonly string[] }) {
  const line = useRef<HTMLDivElement>(null);
  const fit = useMeasuredFitting(line, labels.length, "[data-chip]", labels.join("\n"));
  return <Chips labels={labels} fit={fit} line={line} />;
}

function DefaultLine({ labels }: { labels: readonly string[] }) {
  const line = useRef<HTMLDivElement>(null);
  const fit = useFitting(line, labels.length, "[data-chip]", labels.join("\n"));
  return <Chips labels={labels} fit={fit} line={line} />;
}

describe("how many chips fit whole on a line", () => {
  beforeEach(fakeLine);
  afterEach(() => vi.restoreAllMocks());

  for (const [name, Line] of [
    ["measured", MeasuredLine],
    ["with a default", DefaultLine],
  ] as const) {
    it(`counts again when as many new chips take the old ones' place (${name})`, () => {
      const short = ["aaaaa", "bbbbb", "ccccc"];
      const long = ["a".repeat(14), "b".repeat(14), "c".repeat(14)];
      const { rerender } = render(<Line labels={short} />);
      expect(screen.getByRole("status")).toHaveTextContent("3");

      rerender(<Line labels={long} />);

      expect(screen.getByRole("status")).toHaveTextContent("2");
    });
  }
});
