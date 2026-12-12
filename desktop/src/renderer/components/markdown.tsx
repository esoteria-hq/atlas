// Markdown Atlas wrote, as GitHub-flavoured markdown: no raw HTML, no images, links open outside
// the app.
import { memo, type ReactNode, useRef, useState } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { useTimer } from "../lib/timers";

const PLUGINS = [remarkGfm];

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

function CodeBlock({ children }: { children?: ReactNode }) {
  const preRef = useRef<HTMLPreElement | null>(null);
  const timer = useTimer();
  const [copied, setCopied] = useState(false);

  const copy = () => {
    const text = preRef.current?.textContent ?? "";
    if (!text || typeof navigator === "undefined" || !navigator.clipboard?.writeText) return;
    void navigator.clipboard.writeText(text).then(
      () => {
        setCopied(true);
        timer.start(1800, () => setCopied(false));
      },
      () => {},
    );
  };

  return (
    <div className="markdown-code">
      <button
        type="button"
        className="markdown-copy"
        data-copied={copied ? "true" : undefined}
        aria-label={copied ? "Copied code block" : "Copy code block"}
        onClick={copy}
      >
        {copied ? "Copied" : "Copy"}
      </button>
      <pre ref={preRef}>{children}</pre>
    </div>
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
  pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
  table: ({ children }) => (
    <div className="markdown-table">
      <table>{children}</table>
    </div>
  ),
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
      <ReactMarkdown remarkPlugins={PLUGINS} components={components} skipHtml>
        {text}
      </ReactMarkdown>
    </div>
  );
});
