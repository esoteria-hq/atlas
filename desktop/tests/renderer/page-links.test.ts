// The links in a Rolodex page's markdown (app/person/page-links.ts): [[links]] become markdown
// links named by the linked page, and each link's place inside the app, however the page wrote it.
import { describe, expect, it } from "vitest";
import { placeOfLink, withPageLinks } from "../../src/renderer/app/person/page-links";

const NAMES = new Map([["people/raj-mehta.md", "Raj Mehta"]]);

describe("a page's [[links]]", () => {
  it("name the linked page, keep their own words, and fall back to the path's words", () => {
    expect(withPageLinks("Met [[people/raj-mehta]] and [[companies/acme|the buyer]].", NAMES)).toBe(
      "Met [Raj Mehta](<people/raj-mehta.md>) and [the buyer](<companies/acme.md>).",
    );
    expect(withPageLinks("Also [[people/nina-ross]].", NAMES)).toBe(
      "Also [Nina Ross](<people/nina-ross.md>).",
    );
  });

  it("link a deal page and a topic page as they link a person", () => {
    expect(
      withPageLinks("Part of [[deals/acme-pilot]] and [[topics/series-a|the raise]].", NAMES),
    ).toBe("Part of [Acme Pilot](<deals/acme-pilot.md>) and [the raise](<topics/series-a.md>).");
  });

  it("leave fenced code as it was written", () => {
    const fenced = "```\n[[people/raj-mehta]]\n```";
    expect(withPageLinks(fenced, NAMES)).toBe(fenced);
  });

  it("leave code in a longer fence as it was written, a shorter fence inside it included", () => {
    const fenced = "````\n```\n[[people/raj-mehta]]\n````";
    expect(withPageLinks(fenced, NAMES)).toBe(fenced);
  });
});

describe("where a link leads", () => {
  it("opens a page or a source note however the page wrote its path", () => {
    expect(placeOfLink("people/raj-mehta.md")).toEqual({ page: "people/raj-mehta.md" });
    expect(placeOfLink("./companies/acme")).toEqual({ page: "companies/acme.md" });
    expect(placeOfLink("deals/acme-pilot.md")).toEqual({ page: "deals/acme-pilot.md" });
    expect(placeOfLink("../topics/series-a")).toEqual({ page: "topics/series-a.md" });
    expect(placeOfLink("../raw/2026/10/gm-18c2.md")).toEqual({ source: "raw/2026/10/gm-18c2.md" });
    expect(placeOfLink("raw/2026/10/gm%2018c2.md#quote")).toEqual({
      source: "raw/2026/10/gm 18c2.md",
    });
  });

  it("leaves a web address and anything else to the browser", () => {
    expect(placeOfLink("https://northwind.com")).toBeNull();
    expect(placeOfLink("mailto:priya@northwind.com")).toBeNull();
    expect(placeOfLink("notes/elsewhere.md")).toBeNull();
  });
});
