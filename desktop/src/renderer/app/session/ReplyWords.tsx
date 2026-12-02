// An answer's words with its file cards where its MEDIA: lines name files. While it streams, the
// words still being written are repaired so their markdown reads as it will once done. A link to a
// place in the app (`place-links.ts`) opens it in the main window, at the row it names; one to a
// Rolodex page by its path (`people/lena-fischer.md`, as the pages link each other) opens that page.
import { use } from "react";
import { type Follow, Markdown } from "../../components/markdown";
import { repairStreaming } from "../../components/markdown-repair";
import { splitMedia } from "../../components/media-lines";
import { type Navigator, NavigatorContext } from "../../store/nav";
import { revealRow } from "../shell/reveal-row";
import { FileCards } from "./FileCards";
import { placeOfAnswerLink } from "./place-links";
import { placeOfLink } from "../person";
import { sectionOfPage } from "../rolodex";

/** Where a link in an answer leads, one function per window's navigator: made here, not in
 * ReplyWords, where React's compiler would make it anew with the words, so every Markdown drew
 * again as an answer finished (tests/renders: a reply streaming in). */
const openers = new WeakMap<Navigator, Follow>();
const NOWHERE: Follow = () => null;

function openerOf(navigator: Navigator | null): Follow {
  if (!navigator) return NOWHERE;
  let follow = openers.get(navigator);
  if (!follow) {
    follow = (href) => {
      const place = placeOfAnswerLink(href);
      if (!place) {
        const page = placeOfLink(href);
        if (!page || !("page" in page)) return null;
        return () => navigator.go(sectionOfPage(page.page), { id: page.page });
      }
      return () => {
        navigator.go(place.section, place.tab ? { tab: place.tab } : undefined);
        if (place.anchor) revealRow(place.anchor);
      };
    };
    openers.set(navigator, follow);
  }
  return follow;
}

export function ReplyWords({ text, streaming }: { text: string; streaming: boolean }) {
  // Null outside the main window, where a place link stays words.
  const follow = openerOf(use(NavigatorContext));
  const segments = splitMedia(text, streaming);
  return segments.map((segment, index) => {
    if (segment.kind === "files") return <FileCards key={index} paths={segment.paths} />;
    const writing = streaming && index === segments.length - 1;
    return (
      <Markdown
        key={index}
        text={writing ? repairStreaming(segment.text) : segment.text}
        follow={follow}
      />
    );
  });
}
