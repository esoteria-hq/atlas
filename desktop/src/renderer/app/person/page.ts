// A Rolodex page (person, company, deal or topic) in the main window, loaded when first wanted.
import type { PageFile } from "../window-pages";

const view = () => import("./PersonPage").then((page) => page.PersonPage);

export const pages = {
  person: { loads: "lazy", view },
  company: { loads: "lazy", view },
  deal: { loads: "lazy", view },
  topic: { loads: "lazy", view },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    person: typeof pages.person;
    company: typeof pages.company;
    deal: typeof pages.deal;
    topic: typeof pages.topic;
  }
}
