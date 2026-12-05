// Atlas's words on the sheet as GitHub-flavoured markdown, with no raw HTML and no images.
import { Children, isValidElement, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import "./sheet-markdown.css";

const PLUGINS = [remarkGfm];

const TABLE_ROWS_MOST = 6;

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
  img: ({ src, alt }) =>
    typeof src === "string" && src ? <SheetLink href={src} words={alt || src} /> : <>{alt}</>,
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
