// An answer's words with its file cards where its MEDIA: lines name files.
import { use } from "react";
import { extractPrivateLinkUrls, useLinkTitles } from "../../api/link-titles";
import { type Follow, Markdown } from "../../components/markdown";
import { repairStreaming } from "../../components/markdown-repair";
import { splitMedia } from "../../components/media-lines";
import { type Navigator, NavigatorContext } from "../../store/nav";
import { revealRow } from "../shell/reveal-row";
import { FileCards } from "./FileCards";
import { placeOfAnswerLink } from "./place-links";
import { placeOfLink } from "../person";
import { sectionOfPage } from "../rolodex";

/** Made here, one per navigator: in ReplyWords, React's compiler would remake it with each word. */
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

const titleLookups = new WeakMap<
  ReadonlyMap<string, string>,
  (href: string) => string | undefined
>();

function titleLookupOf(
  titles: ReadonlyMap<string, string>,
): ((href: string) => string | undefined) | undefined {
  if (titles.size === 0) return undefined;
  let lookup = titleLookups.get(titles);
  if (!lookup) {
    lookup = (href: string) => titles.get(href);
    titleLookups.set(titles, lookup);
  }
  return lookup;
}

export function ReplyWords({ text, streaming }: { text: string; streaming: boolean }) {
  const follow = openerOf(use(NavigatorContext));
  const candidates = streaming ? [] : extractPrivateLinkUrls(text);
  const titles = useLinkTitles(candidates, !streaming);
  const linkTitle = titleLookupOf(titles);
  const segments = splitMedia(text, streaming);
  return segments.map((segment, index) => {
    if (segment.kind === "files") return <FileCards key={index} paths={segment.paths} />;
    const writing = streaming && index === segments.length - 1;
    return (
      <Markdown
        key={index}
        text={writing ? repairStreaming(segment.text) : segment.text}
        follow={follow}
        linkTitle={linkTitle}
        streaming={writing}
      />
    );
  });
}
