// Markdown Atlas wrote, as GitHub-flavoured markdown with syntax-highlighted code blocks,
// supercharged tables, and KaTeX math: no raw HTML, no images, links open outside the app.
import "katex/dist/katex.min.css";
import { Fragment, memo, type ReactNode, useState } from "react";
import ReactMarkdown, { defaultUrlTransform, type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { parseSkillHref } from "../lib/skill-links";
import { mathRehypePlugin, mathRemarkPlugin, prepareMathMarkdown } from "../lib/markdown-math";
import { Icon } from "./icon";
import { blockCutter } from "./markdown-blocks";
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

function transformMarkdownUrl(url: string): string {
  if (parseSkillHref(url)) return url;
  return defaultUrlTransform(url);
}

function plainChildrenLabel(children: ReactNode): string {
  if (typeof children === "string") return children;
  if (typeof children === "number") return String(children);
  if (Array.isArray(children)) return children.map(plainChildrenLabel).join("");
  return "";
}

const SKILL_PILL_CLASS =
  "inline-flex max-w-full items-center gap-1 rounded-full bg-paper-2 px-2.5 py-0.5 align-baseline text-meta font-medium text-ink no-underline shadow-line transition-colors duration-150";

type OpenSkill = (target: { id: string; label: string }) => void;

function Outside({
  href,
  children,
  linkTitle,
  onOpenSkill,
}: {
  href?: string | undefined;
  children?: ReactNode;
  linkTitle?: ((href: string) => string | undefined) | undefined;
  onOpenSkill?: OpenSkill | undefined;
}) {
  const skill = parseSkillHref(href);
  if (skill) {
    const label = plainChildrenLabel(children).trim() || skill.id;
    if (!onOpenSkill) {
      return (
        <span data-skill-pill="" data-skill-id={skill.id} className={SKILL_PILL_CLASS}>
          <Icon name="spark" size="xs" className="text-ink-3" />
          <span className="truncate">{children}</span>
        </span>
      );
    }
    return (
      <button
        type="button"
        data-raw="chip"
        data-skill-pill=""
        data-skill-id={skill.id}
        onClick={() => onOpenSkill({ id: skill.id, label })}
        className={`${SKILL_PILL_CLASS} cursor-pointer hover:bg-paper-3 hover:shadow-edge`}
      >
        <Icon name="spark" size="xs" className="text-ink-3" />
        <span className="truncate">{children}</span>
      </button>
    );
  }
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

/** Memoized: a block already written is not parsed again while the ones after it stream. */
const MarkdownBlock = memo(function MarkdownBlock({
  text,
  components,
}: {
  text: string;
  components: Components;
}) {
  return (
    <ReactMarkdown
      remarkPlugins={REMARK_PLUGINS}
      rehypePlugins={REHYPE_PLUGINS}
      urlTransform={transformMarkdownUrl}
      components={components}
      skipHtml
    >
      {text}
    </ReactMarkdown>
  );
});

/** Memoized: an earlier answer is not re-parsed while a later one streams. */
export const Markdown = memo(function Markdown({
  text,
  variant = "answer",
  follow,
  linkTitle,
  onOpenSkill,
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
  /** Opens a read-only skill preview when the user clicks an `atlas-skill:` or
   * `sand-workflow:` pill. */
  onOpenSkill?: OpenSkill | undefined;
  /** True while this markdown is actively receiving streamed deltas. */
  streaming?: boolean | undefined;
}) {
  const [blocksOf] = useState(blockCutter);
  const base = inner ? { ...COMPONENTS, ...STEPPED } : COMPONENTS;
  const components: Components =
    follow || linkTitle || onOpenSkill
      ? {
          ...base,
          a: ({ href, children }) => {
            if (parseSkillHref(href)) {
              return (
                <Outside href={href} onOpenSkill={onOpenSkill}>
                  {children}
                </Outside>
              );
            }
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
        {blocksOf(prepareMathMarkdown(text), streaming).map((block, index) => (
          <Fragment key={index}>
            {index > 0 && "\n"}
            <MarkdownBlock text={block} components={components} />
          </Fragment>
        ))}
      </MarkdownStreamingContext>
    </div>
  );
});
