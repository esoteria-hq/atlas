// The people other pages name, from the Rolodex's pages: the people a calendar's guests are, never
// everyone.
import type { RolodexPageEntry, RolodexTab } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import type { Band, Person, PersonRelationship } from "./people";
import type { RolodexApi } from "./rolodex-pages";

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

const relationshipOf = (said: RolodexPageEntry["relationship"]): PersonRelationship =>
  said === "unsure" ? null : said;

export function personOf(page: RolodexPageEntry): Person {
  return {
    id: page.path,
    email: page.emails[0] ?? "",
    name: page.name,
    title: page.title,
    company: page.company_name,
    relationship: relationshipOf(page.relationship),
    also: page.emails.slice(1),
    profile: {
      band: page.tab ? BANDS[page.tab] : "everyoneElse",
      tags: page.labels,
      lastTouch: page.last_touch,
      openDeal: {
        amount: page.open_deal?.amount ?? null,
        currency: page.open_deal?.currency ?? null,
      },
      flags: {
        pitch: page.pitch,
        colleague: page.colleague,
        doNotContact: page.left_out !== null,
      },
    },
  };
}

export function rolodexSources(engine: EngineClient): Pick<RolodexApi, "people"> {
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
