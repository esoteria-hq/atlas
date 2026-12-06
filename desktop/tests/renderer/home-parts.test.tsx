// A list on Home and Needs you is rows flat on the page.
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
  expect(second).toHaveClass("unread-rest", "[&>div]:border-transparent");
  expect(second).not.toHaveClass("raise");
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
  expect(rest).not.toMatch(/outline/);
  expect(rest).not.toMatch(/shadow-raise/);
});
