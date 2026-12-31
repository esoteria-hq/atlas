// What is known of an app with no picture of it yet: what its newest job was asked, how that
// stands, and when.
import { agoIn } from "../../../lib/shelf-days";
import { filesWords, newestOf, type Project, stateWords } from "./sites";

export function appFacts(project: Project, now: number, zone: string | undefined): string[] {
  const newest = newestOf(project);
  if (!newest) return [];
  const when = [filesWords(newest), agoIn(newest.started_at * 1000, now, zone)];
  return [newest.title, stateWords(newest) ?? "", when.filter(Boolean).join(" · ")].filter(Boolean);
}
