// Opening a Rolodex page in the main window, by its path or by a handle a person's page holds.
import { useNavigator } from "../../store/nav";
import type { Section } from "../shell/nav";

const SECTION_OF_FOLDER: Partial<Record<string, Section>> = {
  companies: "company",
  deals: "deal",
  topics: "topic",
};

export const sectionOfPage = (id: string): Section =>
  SECTION_OF_FOLDER[id.split("/")[0] ?? ""] ?? "person";

export function useOpenPage() {
  const navigator = useNavigator();
  return (id: string) => navigator.go(sectionOfPage(id), { id });
}
