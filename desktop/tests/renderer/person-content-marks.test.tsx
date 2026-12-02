// R133 (RULINGS-R5-VERDICT, checkpoint 13): Atlas's own words are counted by markup. On Person
// the name, the role and company line, each value in the head's status line, the address in the
// facts' bar and each value under it, and every fold head whose words come from the page are
// marked `data-content`; the words "Last in touch", "On this page", "Contact" and "Reached at"
// are Atlas's own and are not.
// R132: a fold head is a key whose focus outline hugs its chevron and words, never the column,
// and it takes the outline alone (no raise); Settings' sections are a navigation list: outline
// and their selected fill, no raise.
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
  // The facts' bar, folded: its summary's address is content, its own words are not.
  const bar = screen.getByRole("button", { name: /^On this page/ });
  expect([...bar.querySelectorAll("[data-content]")].map((element) => element.textContent)).toEqual(
    ["priya@northwind.com"],
  );
  await user.click(bar);
  expect(marked("Priya Shah")).toBe(true);
  expect(inContent("VP Sales")).toBe(true);
  expect(inContent("Northwind")).toBe(true);
  // The status line: the kind and the day are content, "Last in touch" is not.
  expect(screen.getByText("Last in touch", { exact: false })).toBeInTheDocument();
  expect(marked("Oct 22")).toBe(true);
  expect(inContent("Last in touch")).toBe(false);
  // On this page: the values are content, the terms are not.
  expect(marked("priya@northwind.com")).toBe(true);
  expect(marked("Oct 23")).toBe(true);
  for (const words of ["On this page", "Contact", "Reached at", "Page updated", "Show", "Hide"])
    expect(inContent(words)).toBe(false);
  // Every fold head's words come from the page.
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
