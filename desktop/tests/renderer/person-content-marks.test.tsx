// Atlas's own words are counted by markup.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";

const SECTIONS = [
  { heading: "About them", preview: "VP Sales", markdown: "Priya runs the Northwind pilot." },
  { heading: "What matters to her", preview: "Speed", markdown: "- A pilot that ships fast." },
  {
    heading: "Touches from mail and calendar",
    preview: "One touch",
    markdown: "- 2026-10-22 · email · She asked for pricing by Friday.",
  },
];

async function openPriya() {
  const engine = new FakeEngine();
  engine.rolodexPages.add(
    pageOf(
      entryOf({
        path: "people/priya-shah.md",
        name: "Priya Shah",
        title: "VP Sales",
        company_name: "Northwind",
        relationship: "prospect",
        tab: "clients",
        emails: ["priya@northwind.com"],
      }),
      { handles: ["priya@northwind.com"], sections: SECTIONS },
    ),
  );
  const window = await openMainWindow({ engine });
  await railTo(window.user, "Rolodex");
  await window.user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", { name: /Priya Shah/ }),
  );
  await screen.findByRole("heading", { level: 1, name: "Priya Shah" });
  return window;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

const marked = (text: string) =>
  [...document.querySelectorAll("main [data-content]")].some(
    (element) => element.textContent?.trim() === text,
  );
const inContent = (words: string) =>
  [...document.querySelectorAll("main [data-content]")].some((element) =>
    element.textContent?.includes(words),
  );

it("R133: marks Person's content, and leaves Atlas's own words unmarked", async () => {
  const { user } = await openPriya();
  const bar = screen.getByRole("button", { name: /^On this page/ });
  expect([...bar.querySelectorAll("[data-content]")].map((element) => element.textContent)).toEqual(
    ["priya@northwind.com"],
  );
  await user.click(bar);
  expect(marked("Priya Shah")).toBe(true);
  expect(inContent("VP Sales")).toBe(true);
  expect(inContent("Northwind")).toBe(true);
  expect(screen.getByText("Last in touch", { exact: false })).toBeInTheDocument();
  expect(marked("Oct 22")).toBe(true);
  expect(inContent("Last in touch")).toBe(false);
  expect(marked("priya@northwind.com")).toBe(true);
  expect(marked("Oct 23")).toBe(true);
  for (const words of ["On this page", "Contact", "Reached at", "Page updated", "Show", "Hide"])
    expect(inContent(words)).toBe(false);
  for (const { heading } of SECTIONS) expect(marked(heading)).toBe(true);
});

it("R132: a fold head's focus box hugs its words; it takes no raise", async () => {
  await openPriya();
  const head = screen.getByRole("button", { name: "About them" });
  expect(head).toHaveClass("inline-flex", "w-fit");
  expect(head).not.toHaveClass("w-full");
  expect(head.className).not.toMatch(/raise/);
});

it("R132: Settings' sections show the outline and their fill, never the raise", async () => {
  const { user } = await openMainWindow();
  await railTo(user, "Settings");
  const sections = within(await screen.findByRole("navigation", { name: "Settings" }));
  for (const section of sections.getAllByRole("button"))
    expect(section.className).not.toMatch(/raise/);
});
