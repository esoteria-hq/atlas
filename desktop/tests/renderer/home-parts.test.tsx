// A list on Home and Needs you is rows flat on the page (REDESIGN-R5 P2, FIX-SPEC-R5 R2): no
// sheet around them, a hairline from the text column between rows and none above the first, and
// an unread row on the resting card with its hairlines stepping aside (R134: the raise is the
// keyboard's place, never unread at rest).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { HomeMore, HomeRow, HomeRows } from "../../src/renderer/app/home/home-parts";

const rows = (unread = false) =>
  render(
    <HomeRows>
      <HomeRow icon="mail" title="First" onOpen={() => undefined} label="First" />
      <HomeRow icon="mail" title="Second" onOpen={() => undefined} label="Second" unread={unread} />
      <HomeMore words="4 more today" onOpen={() => undefined} />
    </HomeRows>,
  );

it("draws no sheet around the rows and a hairline from the text column between them", () => {
  rows();
  const list = screen.getByRole("list");
  expect(list.className).not.toMatch(/rounded|shadow|overflow-hidden/);
  const first = screen.getByRole("button", { name: "First" });
  const line = first.querySelector(":scope > div");
  // The hairline is the text column's, after the mark; the first row's carries the rule that
  // drops it.
  expect(line).toHaveClass("border-t", "border-hair-2", "[li:first-child_&]:border-t-0");
  expect(first.firstElementChild).not.toBe(line);
  expect(first.closest("li")?.className ?? "").not.toMatch(/(^| )border-t( |$)/);
  expect(first).toHaveAttribute("data-roving");
  expect(screen.getByRole("button", { name: /4 more today/ })).toHaveAttribute("data-roving");
});

it("raises only the keyboard's place; an unread row at rest wears the resting card (R134)", () => {
  rows(true);
  const first = screen.getByRole("button", { name: "First" });
  expect(first.className).toContain(
    "[:root[data-keyboard]_&:focus-visible]:[box-shadow:var(--shadow-raise)]",
  );
  expect(first).not.toHaveClass("raise");
  const second = screen.getByRole("button", { name: "Second" });
  // Unread at rest is not the keyboard's place: white, the hairline and the resting shadow.
  expect(second).toHaveClass("unread-rest", "[&>div]:border-transparent");
  expect(second).not.toHaveClass("raise");
  // Under the keyboard it steps up to the raise like any row.
  expect(second.className).toContain(
    "[:root[data-keyboard]_&:focus-visible]:[box-shadow:var(--shadow-raise)]",
  );
  expect(second.closest("li")).toHaveClass("[&+li_div]:border-transparent");
});

it("paper.css draws unread at rest with the card shadow, no outline, at weight 500 (R134)", () => {
  const css = readFileSync(
    join(__dirname, "../../src/renderer/components/ui/paper.css"),
    "utf8",
  ).replace(/\/\*[\s\S]*?\*\//g, "");
  const rest = /\.unread-rest\s*\{([^{}]*)\}/.exec(css)?.[1] ?? "";
  expect(rest).toMatch(/box-shadow:\s*var\(--shadow-card\);/);
  expect(rest).toMatch(/background:\s*var\(--color-paper-2\);/);
  expect(rest).toMatch(/font-weight:\s*500;/);
  // No outline of its own: only focus draws one (the window's 2 px ink :focus-visible).
  expect(rest).not.toMatch(/outline/);
  expect(rest).not.toMatch(/shadow-raise/);
});
