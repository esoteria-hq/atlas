// Opening a Rolodex page in the main window: a person's page, a company's, a deal's or a topic's,
// named by its path (people/priya-shah.md, companies/northwind.md, deals/northwind-pilot.md,
// topics/series-a-fundraise.md), or a person's found by a handle on it (an email address or a
// phone) from a page that knows only that.
import { useNavigator } from "../../store/nav";
import type { Section } from "../shell/nav";

/** The screen each folder's pages open on; anything else is a person's (a handle finds a person). */
const SECTION_OF_FOLDER: Partial<Record<string, Section>> = {
  companies: "company",
  deals: "deal",
  topics: "topic",
};

/** The screen a page opens on. */
export const sectionOfPage = (id: string): Section =>
  SECTION_OF_FOLDER[id.split("/")[0] ?? ""] ?? "person";

/** Opens the page at a path, or the page holding a handle, in place: Back returns here. */
export function useOpenPage() {
  const navigator = useNavigator();
  return (id: string) => navigator.go(sectionOfPage(id), { id });
}
