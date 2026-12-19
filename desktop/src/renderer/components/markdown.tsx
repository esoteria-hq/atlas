// Markdown Atlas wrote, as GitHub-flavoured markdown with syntax-highlighted code blocks,
// supercharged tables, and KaTeX math: no raw HTML, no images, links open outside the app.
import "katex/dist/katex.min.css";
import { memo, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { mathRehypePlugin, mathRemarkPlugin, prepareMathMarkdown } from "../lib/markdown-math";
import { MarkdownCodeBlock, MarkdownStreamingContext } from "./markdown-code";
import { MarkdownTable } from "./markdown-table";

const REMARK_PLUGINS = [remarkGfm, mathRemarkPlugin];
const REHYPE_PLUGINS = [mathRehypePlugin];

/** How a link to a place in the app starts (`app/session/place-links.ts`): one nothing follows is
 * words, never a link out. */
export const PLACE_LINK = "#atlas/";

const LEAVES = /^(?:[a-z][a-z0-9+.-]*:|\/\/)/i;
const SCHEME = /^https?:\/\//i;

function isBareUrlLabel(href: string, children: ReactNode): boolean {
  const label =
    typeof children === "string"
      ? children
      : Array.isArray(children) && children.every((child) => typeof child === "string")
        ? children.join("")
        : null;
  if (label === null) return false;
  const trimmed = label.trim();
  if (!trimmed) return false;
  const bare = href.replace(SCHEME, "");
  const normalized = trimmed.replace(SCHEME, "");
  return (
    trimmed === href ||
    normalized === bare ||
    `${normalized}/` === bare ||
    normalized === `${bare}/`
  );
}

function Outside({
  href,
  children,
  linkTitle,
}: {
  href?: string | undefined;
  children?: ReactNode;
  linkTitle?: ((href: string) => string | undefined) | undefined;
}) {
  if (href?.startsWith(PLACE_LINK) || (href && !LEAVES.test(href))) return <>{children}</>;
  if (!href) return <>{children} (link unavailable)</>;
  const resolved = linkTitle && isBareUrlLabel(href, children) ? linkTitle(href) : undefined;
  return (
    <a href={href} title={resolved ? href : undefined} target="_blank" rel="noreferrer">
      {resolved ?? children}
    </a>
  );
}

const COMPONENTS: Components = {
  a: ({ href, children }) => <Outside href={href}>{children}</Outside>,
  // An image would load from wherever the reply points, telling its sender it was read: it stays a
  // link.
  img: ({ src, alt }) =>
    typeof src === "string" && src ? (
      <a href={src} target="_blank" rel="noreferrer">
        {alt || src}
      </a>
    ) : (
      <>{alt}</>
    ),
  pre: ({ children }) => <MarkdownCodeBlock>{children}</MarkdownCodeBlock>,
  table: ({ children }) => <MarkdownTable>{children}</MarkdownTable>,
};

/** Where a link leads inside the app, as going there; null for a link that leaves it. */
export type Follow = (href: string) => (() => void) | null;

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
  linkTitle,
  inner = false,
  streaming = false,
}: {
  text: string;
  /**
   * Inside a page whose title is its one h1: the text's own headings step down a level, looking the
   * same.
   */
  inner?: boolean | undefined;
  /** A document keeps its headings' sizes and a reading measure; an answer's are one size. */
  variant?: "answer" | "document" | undefined;
  /** Links that lead inside the app, opened there instead of in the browser. */
  follow?: Follow | undefined;
  /** Resolved title for a bare external URL, leaving explicit markdown labels untouched. */
  linkTitle?: ((href: string) => string | undefined) | undefined;
  /** True while this markdown is actively receiving streamed deltas. */
  streaming?: boolean | undefined;
}) {
  const base = inner ? { ...COMPONENTS, ...STEPPED } : COMPONENTS;
  const components: Components =
    follow || linkTitle
      ? {
          ...base,
          a: ({ href, children }) => {
            const go = href && follow ? follow(href) : null;
            if (!go) {
              return (
                <Outside href={href} linkTitle={linkTitle}>
                  {children}
                </Outside>
              );
            }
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
      <MarkdownStreamingContext value={streaming}>
        <ReactMarkdown
          remarkPlugins={REMARK_PLUGINS}
          rehypePlugins={REHYPE_PLUGINS}
          components={components}
          skipHtml
        >
          {prepareMathMarkdown(text)}
        </ReactMarkdown>
      </MarkdownStreamingContext>
    </div>
  );
});
