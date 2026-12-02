// Atlas's words on the sheet as GitHub-flavoured markdown (old Atlas's Md face in the pill,
// ADR-1065): lists, bold, short headings and links, styled by sheet-markdown.css, never Tailwind.
// No raw HTML and no images; a link opens in the browser. Tab and Copy take the plain words.
import { Children, isValidElement, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import "./sheet-markdown.css";

const PLUGINS = [remarkGfm];

/** The most body rows a Markdown table shows in the capsule (P23). */
const TABLE_ROWS_MOST = 6;

/** A link the sheet can open: through the bridge, which lets only web and mail links out. */
function SheetLink({ href, words }: { href: string | undefined; words: ReactNode }) {
  if (!href) return <>{words}</>;
  return (
    <a
      href={href}
      onClick={(event) => {
        event.preventDefault();
        window.atlas.links.open(href);
      }}
    >
      {words}
    </a>
  );
}

const COMPONENTS: Components = {
  a: ({ href, children }) => <SheetLink href={href} words={children} />,
  // An image would load from wherever the answer points: it stays a link the rep may open.
  img: ({ src, alt }) =>
    typeof src === "string" && src ? <SheetLink href={src} words={alt || src} /> : <>{alt}</>,
  // A table scrolls sideways rather than crushing its columns into the sheet; one longer than six
  // body rows shows six and says how many more (P23): the rest is the window's.
  table: ({ children }) => (
    <div className="sheet-table">
      <table>{children}</table>
    </div>
  ),
  tbody: ({ children }) => {
    const rows = Children.toArray(children).filter(isValidElement);
    if (rows.length <= TABLE_ROWS_MOST) return <tbody>{rows}</tbody>;
    return (
      <>
        <tbody>{rows.slice(0, TABLE_ROWS_MOST)}</tbody>
        <caption className="sheet-table-more">{`${rows.length - TABLE_ROWS_MOST} more rows`}</caption>
      </>
    );
  },
};

export function SheetMarkdown({ text, className }: { text: string; className: string }) {
  return (
    <div className={`sheet-md ${className}`}>
      <ReactMarkdown remarkPlugins={PLUGINS} components={COMPONENTS} skipHtml>
        {text}
      </ReactMarkdown>
    </div>
  );
}
