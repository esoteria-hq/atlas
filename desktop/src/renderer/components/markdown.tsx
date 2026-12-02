// Markdown Atlas wrote (a finished answer, a document, a Rolodex page) as GitHub-flavoured markdown
// in old Atlas's answer face (markdown.css): no raw HTML, no images, links open outside the app
// unless the page says one leads somewhere inside it (`follow`: a Rolodex page's links).
import { memo, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

const PLUGINS = [remarkGfm];

/** How a link to a place in the app starts (`app/session/place-links.ts`): one nothing follows is
 * words, never a link out. */
export const PLACE_LINK = "#atlas/";

/** A web address or another scheme's (`https:`, `mailto:`), which leaves the app. */
const LEAVES = /^(?:[a-z][a-z0-9+.-]*:|\/\/)/i;

/** A link out of the app; a sanitized (unsafe) one comes back with an empty href, and keeps its
 * words without the anchor, as does a link to a place in the app nothing here opens and a path
 * with no address (`log.md`), which leads nowhere outside it. */
function Outside({ href, children }: { href?: string; children?: ReactNode }) {
  return href?.startsWith(PLACE_LINK) || (href && !LEAVES.test(href)) ? (
    <>{children}</>
  ) : href ? (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  ) : (
    <>{children} (link unavailable)</>
  );
}

const COMPONENTS: Components = {
  a: ({ href, children }) => <Outside href={href}>{children}</Outside>,
  // An image would load from wherever the reply points (and tell its sender it was read): it
  // stays a link the rep can choose to open.
  img: ({ src, alt }) =>
    typeof src === "string" && src ? (
      <a href={src} target="_blank" rel="noreferrer">
        {alt || src}
      </a>
    ) : (
      <>{alt}</>
    ),
  table: ({ children }) => (
    <div className="markdown-table">
      <table>{children}</table>
    </div>
  ),
};

/** Where a link leads inside the app, as going there; null for a link that leaves it. */
export type Follow = (href: string) => (() => void) | null;

/** Headings a level down, each keeping the look of the level it was written at. */
const STEPPED: Components = {
  h1: ({ children }) => <h2 data-level="1">{children}</h2>,
  h2: ({ children }) => <h3 data-level="2">{children}</h3>,
  h3: ({ children }) => <h4 data-level="3">{children}</h4>,
  h4: ({ children }) => <h5 data-level="4">{children}</h5>,
  h5: ({ children }) => <h6 data-level="5">{children}</h6>,
};

/** Memoized: an earlier answer is not re-parsed while a later one streams. */
export const Markdown = memo(function Markdown({
  text,
  variant = "answer",
  follow,
  inner = false,
}: {
  text: string;
  /** Inside a page whose title is its one h1 (an open document): the text's own headings step
   * down a level, h1 to h2 and on, looking the same (R28). */
  inner?: boolean;
  /** A document keeps its headings' sizes and a reading measure; an answer's are one size. */
  variant?: "answer" | "document";
  /** Links that lead inside the app, opened there instead of in the browser. */
  follow?: Follow;
}) {
  const base = inner ? { ...COMPONENTS, ...STEPPED } : COMPONENTS;
  const components: Components = follow
    ? {
        ...base,
        a: ({ href, children }) => {
          const go = href ? follow(href) : null;
          if (!go) return <Outside href={href}>{children}</Outside>;
          return (
            <a
              href={href}
              onClick={(event) => {
                event.preventDefault();
                go();
              }}
            >
              {children}
            </a>
          );
        },
      }
    : base;
  return (
    <div className={variant === "document" ? "markdown markdown-document" : "markdown"}>
      <ReactMarkdown remarkPlugins={PLUGINS} components={components} skipHtml>
        {text}
      </ReactMarkdown>
    </div>
  );
});
