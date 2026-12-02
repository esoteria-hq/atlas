// The people other pages name (the Calendar, a meeting's people, ⌘K), from the Rolodex's pages
// (rolodex.pages): each person page as the view model those pages show (api/people.ts), named by
// its path; the people a calendar's guests are, never everyone. The Rolodex itself reads its pages
// a screen at a time (rolodex-pages.ts).
import type { RolodexPageEntry, RolodexTab } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import type { Band, Person, Relationship } from "./people";
import type { AtlasSources } from "./sources";

/** The engine's tabs in the Rolodex's own names. */
const BANDS: Record<RolodexTab, Band> = {
  clients: "clients",
  prospects: "prospects",
  partners: "partners",
  investors: "investors",
  advisors: "advisors",
  vendors: "vendors",
  not_sure_yet: "met",
  no_reply_yet: "oneway",
  pitches: "pitches",
  colleagues: "team",
  personal: "setaside",
};

/** A person page's relationship; the engine's "unsure" is none. */
const relationshipOf = (said: RolodexPageEntry["relationship"]): Relationship =>
  said === "unsure" ? null : said;

/** A person page as the pages that name people show them. */
export function personOf(page: RolodexPageEntry): Person {
  return {
    id: page.path,
    email: page.emails[0] ?? "",
    name: page.name,
    band: page.tab ? BANDS[page.tab] : "everyoneElse",
    title: page.title,
    company: page.company_name,
    relationship: relationshipOf(page.relationship),
    pitch: page.pitch,
    colleague: page.colleague,
    doNotContact: page.left_out !== null,
    also: page.emails.slice(1),
    tags: page.labels,
    lastTouch: page.last_touch,
    openAmount: page.open_deal?.amount ?? null,
    openCurrency: page.open_deal?.currency ?? null,
  };
}

/** The people a calendar's guests are, asked of the engine. */
export function rolodexSources(engine: EngineClient): Pick<AtlasSources, "people"> {
  return {
    people: async (named) => {
      const read = await engine.request("rolodex.pages", { named: [...named] });
      return {
        people: read.pages.filter((page) => page.kind === "person").map(personOf),
        reading: null,
      };
    },
  };
}
