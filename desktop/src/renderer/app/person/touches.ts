// A page's touches (each line a day, then what passed between them), read for the days they name.
import type { RolodexPage } from "../../api/rolodex-pages";

type Section = Pick<RolodexPage["sections"][number], "heading" | "markdown">;

const DATED = /^[-*] (\d{4}-\d{2}-\d{2}) · (.*)$/;

/** How they were in touch, where the line leads with one of the few ways that have a picture. */
const KIND = /^(email|meeting|call) · (?=\S)/;

interface Touch {
  day: string;
  kind: "email" | "meeting" | "call" | null;
  words: string;
}

export const isTouches = (heading: string) => heading.trim().toLowerCase().startsWith("touches");

/** The words of a line of markdown, its links and marks taken off. */
export const plainWords = (markdown: string) =>
  markdown
    .replace(/\[\[([^\]|]+)\|([^\]]+)\]\]/g, "$2")
    .replace(/\[\[(?:[^\]]*\/)?([^\]]+?)(?:\.md)?\]\]/g, (_, slug: string) =>
      slug.replace(/-/g, " "),
    )
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[*_`]/g, "")
    .trim();

const kindOf = (said: string | undefined): Touch["kind"] =>
  said === "email" || said === "meeting" || said === "call" ? said : null;

/** The section's lines as touches; null when any line of it isn't a dated one, so nothing on it is
 * dropped. */
export function touchesOf(markdown: string): Touch[] | null {
  const lines = markdown.split("\n").filter((line) => line.trim());
  const touches = lines.map((line) => {
    const found = DATED.exec(line);
    if (!found) return null;
    const words = found[2] ?? "";
    const kind = KIND.exec(words);
    return {
      day: found[1] ?? "",
      kind: kindOf(kind?.[1]),
      words: kind ? words.slice(kind[0].length) : words,
    };
  });
  return touches.length > 0 && touches.every((touch) => touch !== null) ? touches : null;
}

/** The touches of every section that holds nothing else: the ones the line can draw whole. */
export const touchLines = (sections: readonly Section[]): Touch[] =>
  sections.filter(isDrawn).flatMap((section) => touchesOf(section.markdown) ?? []);

/** The newest touches in plain words, for a page that isn't theirs. */
export const plainTouches = (sections: readonly Section[]): Touch[] =>
  sections
    .filter((section) => isTouches(section.heading))
    .flatMap((section) => touchesOf(section.markdown) ?? [])
    .map((touch) => ({ ...touch, words: plainWords(touch.words) }))
    .sort((a, b) => b.day.localeCompare(a.day));

/** Whether the line of days says all this section says, so its words aren't said again. */
export const isDrawn = (section: Section): boolean =>
  isTouches(section.heading) && touchesOf(section.markdown) !== null;
