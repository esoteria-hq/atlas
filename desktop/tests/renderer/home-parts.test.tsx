// A list on Home and Needs you is rows flat on the page.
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
