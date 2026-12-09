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

it("marks Person's content, and leaves Atlas's own words unmarked", async () => {
  const { user } = await openPriya();
  expect(marked("Priya Shah")).toBe(true);
  expect(inContent("VP Sales")).toBe(true);
  expect(inContent("Northwind")).toBe(true);
  expect(screen.getByText("Last in touch", { exact: false })).toBeInTheDocument();
  expect(marked("Oct 22")).toBe(true);
  expect(inContent("Last in touch")).toBe(false);
  expect(marked("priya@northwind.com")).toBe(true);
  expect(marked("About them")).toBe(true);
  expect(marked("What matters to her")).toBe(true);

  await user.click(screen.getByRole("tab", { name: "History & touches" }));
  expect(marked("Touches from mail and calendar")).toBe(true);

  await user.click(screen.getByRole("tab", { name: "Details & notes" }));
  expect(marked("Oct 23")).toBe(true);
  for (const words of [
    "Overview",
    "History & touches",
    "Details & notes",
    "Contact",
    "Reached at",
    "Page updated",
  ])
    expect(inContent(words)).toBe(false);
});
