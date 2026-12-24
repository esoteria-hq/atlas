// An answer's words with its file cards where its MEDIA: lines name files.
import { use, useState } from "react";
import { extractPrivateLinkUrls, useLinkTitles } from "../../api/link-titles";
import { type Follow, Markdown } from "../../components/markdown";
import { repairStreaming } from "../../components/markdown-repair";
import { splitMedia } from "../../components/media-lines";
import { type Navigator, NavigatorContext } from "../../store/nav";
import { revealRow } from "../shell/reveal-row";
import { FileCards } from "./FileCards";
import { placeOfAnswerLink } from "./place-links";
import { PrLinkCard } from "./PrLinkCard";
import { splitStandalonePrLinks } from "./pr-links";
import { SkillPreviewModal } from "./SkillPreviewModal";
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
  const [previewSkill, setPreviewSkill] = useState<{ id: string; label: string } | null>(null);
  const segments = splitMedia(text, streaming);
  const nonPrText = segments
    .flatMap((segment, index) => {
      if (segment.kind !== "words") return [];
      const writing = streaming && index === segments.length - 1;
      return splitStandalonePrLinks(segment.text, writing)
        .filter((part) => part.kind === "text")
        .map((part) => part.text);
    })
    .join("\n");
  const candidates = streaming ? [] : extractPrivateLinkUrls(nonPrText);
  const titles = useLinkTitles(candidates, !streaming);
  const linkTitle = titleLookupOf(titles);
  return (
    <>
      {segments.map((segment, index) => {
        if (segment.kind === "files") return <FileCards key={index} paths={segment.paths} />;
        const writing = streaming && index === segments.length - 1;
        const parts = splitStandalonePrLinks(segment.text, writing);
        return parts.map((part, partIndex) => {
          if (part.kind === "pr") {
            return <PrLinkCard key={`${index}-pr-${partIndex}`} target={part.target} />;
          }
          const writingPart = writing && partIndex === parts.length - 1;
          return (
            <Markdown
              key={`${index}-md-${partIndex}`}
              text={writingPart ? repairStreaming(part.text) : part.text}
              follow={follow}
              linkTitle={linkTitle}
              onOpenSkill={setPreviewSkill}
              streaming={writingPart}
            />
          );
        });
      })}
      {previewSkill && (
        <SkillPreviewModal
          skillId={previewSkill.id}
          fallbackLabel={previewSkill.label}
          onClose={() => setPreviewSkill(null)}
        />
      )}
    </>
  );
}
