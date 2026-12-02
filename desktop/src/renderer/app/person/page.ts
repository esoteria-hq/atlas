// A person's, a company's, a deal's and a topic's page in the main window, one view loaded when
// first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

const view = () => import("./PersonPage").then((page) => page.PersonPage);

export const pages = {
  person: { loads: "lazy", view },
  company: { loads: "lazy", view },
  deal: { loads: "lazy", view },
  topic: { loads: "lazy", view },
} satisfies PageFile;

declare module "../shell/nav" {
  interface Places {
    person: typeof pages.person;
    company: typeof pages.company;
    deal: typeof pages.deal;
    topic: typeof pages.topic;
  }
}
