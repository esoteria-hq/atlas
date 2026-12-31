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
  await railTo(window.user, "People");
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
  await openPriya();
  expect(marked("Priya Shah")).toBe(true);
  expect(inContent("VP Sales")).toBe(true);
  expect(inContent("Northwind")).toBe(true);
  expect(marked("priya@northwind.com")).toBe(true);
  expect(marked("Client")).toBe(true);
  expect(marked("What matters to her")).toBe(true);

  // Her last touch, named and dated under the line of days.
  const line = screen.getByRole("region", { name: "Timeline with Priya" });
  expect(
    within(line).getByRole("button", { name: /^Oct 22: She asked for pricing/ }),
  ).toBeVisible();
  expect(inContent("She asked for pricing by Friday.")).toBe(true);

  expect(marked("Page history")).toBe(false);
  for (const words of ["Timeline with", "Today", "Page history"])
    expect(inContent(words)).toBe(false);
});
