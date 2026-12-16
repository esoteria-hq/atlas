// An email's words as they will arrive (atlas/integrations/email_format.py draws the same marks).
import { Fragment, type ReactNode } from "react";

const LINK = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g;
const BARE = /(?<![(\w"'=])(https?:\/\/[^\s<>()[\]]+[^\s<>()[\].,;:!?'"])/g;
const BOLD = /\*\*(?=\S)(.+?)(?<=\S)\*\*/g;
const HEADING = /^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t#]*$/gm;
const ITALIC =
  /(?<![*\w])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![*\w])|(?<![_\w])_(?=[^\s_])([^_\n]+?)(?<=[^\s_])_(?![_\w])/g;
const BULLET = /^\s*[-*]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;
const SHORT = 42;

export function EmailWords({
  body,
  signature = "",
  signatureRemoved = false,
  footer = "",
}: {
  body: string;
  signature?: string;
  signatureRemoved?: boolean;
  footer?: string;
}) {
  const paragraphs = body
    .replace(HEADING, "**$1**")
    .replace(/^\n+|\n+$/g, "")
    .split(/\n\s*\n/);
  return (
    <div className="letter m-0 mt-1 flex flex-col gap-3 border-l-2 border-hair pl-3.5 leading-[1.65] [overflow-wrap:anywhere] text-ink-2">
      {paragraphs.map((paragraph, index) => (
        <Fragment key={index}>{blocks(paragraph)}</Fragment>
      ))}
      <SignedOff signature={signature} signatureRemoved={signatureRemoved} footer={footer} />
    </div>
  );
}

export function SignedOff({
  signature,
  signatureRemoved = false,
  onToggleSignature,
  footer,
}: {
  signature: string;
  signatureRemoved?: boolean;
  onToggleSignature?: (() => void) | undefined;
  footer: string;
}) {
  const hasSignature = Boolean(signature.trim());
  return (
    <>
      {hasSignature && !signatureRemoved && (
        <div className="flex flex-col gap-1">
          <p aria-label="Your signature" className="m-0 whitespace-pre-line text-meta text-ink-3">
            {signature.trim()}
          </p>
          {onToggleSignature && (
            <button
              type="button"
              onClick={onToggleSignature}
              className="self-start rounded-[4px] text-faint text-ink-3 underline decoration-hair underline-offset-[3px] hover:text-ink hover:decoration-ink focus-visible:bg-paper-3 focus-visible:outline-none"
            >
              Remove signature
            </button>
          )}
        </div>
      )}
      {hasSignature && signatureRemoved && onToggleSignature && (
        <p className="m-0 flex flex-wrap items-baseline gap-x-2 text-faint text-ink-3">
          <span>Signature removed</span>
          <button
            type="button"
            onClick={onToggleSignature}
            className="rounded-[4px] text-ink-2 underline decoration-hair underline-offset-[3px] hover:text-ink hover:decoration-ink focus-visible:bg-paper-3 focus-visible:outline-none"
          >
            Restore signature
          </button>
        </p>
      )}
      {footer.trim() && (
        <p
          aria-label="Every email ends with"
          className="m-0 whitespace-pre-line text-faint text-ink-3"
        >
          {footer.trim()}
        </p>
      )}
    </>
  );
}

/** Validates an external web link so only http/https URLs render as clickable anchors. */
export function safeHttpUrl(raw?: string | null): string | null {
  if (!raw) return null;
  try {
    const url = new URL(raw.trim());
    return url.protocol === "http:" || url.protocol === "https:" ? url.toString() : null;
  } catch {
    return null;
  }
}

function blocks(paragraph: string): ReactNode[] {
  const shown: ReactNode[] = [];
  let words: string[] = [];
  let listed: { ordered: boolean; items: string[] } | null = null;
  const closeWords = () => {
    if (words.length === 0) return;
    const lines = words;
    shown.push(
      <p key={shown.length} className="m-0">
        {lines.map((line, i) => (
          <Fragment key={i}>
            {i > 0 && <br />}
            {inline(line)}
          </Fragment>
        ))}
      </p>,
    );
    words = [];
  };
  const closeList = () => {
    if (!listed) return;
    const { ordered, items } = listed;
    const List = ordered ? "ol" : "ul";
    shown.push(
      <List
        key={shown.length}
        className={`m-0 flex flex-col gap-0.5 pl-5 ${ordered ? "list-decimal" : "list-disc"}`}
      >
        {items.map((item, i) => (
          <li key={i}>{inline(item)}</li>
        ))}
      </List>,
    );
    listed = null;
  };
  for (const line of paragraph.split("\n")) {
    const bullet = BULLET.exec(line);
    const number = NUMBERED.exec(line);
    const item = bullet ?? number;
    if (!item) {
      closeList();
      words.push(line);
      continue;
    }
    closeWords();
    const ordered = !bullet;
    if (listed && listed.ordered !== ordered) closeList();
    listed ??= { ordered, items: [] };
    listed.items.push(item[1] ?? "");
  }
  closeList();
  closeWords();
  return shown;
}

function inline(line: string): ReactNode[] {
  const out: ReactNode[] = [];
  let at = 0;
  for (const match of line.matchAll(LINK)) {
    out.push(...bareLinks(line.slice(at, match.index), out.length));
    out.push(
      <Link key={`l${out.length}`} href={match[2] ?? ""}>
        {bold(match[1] ?? "", `w${out.length}`)}
      </Link>,
    );
    at = (match.index ?? 0) + match[0].length;
  }
  out.push(...bareLinks(line.slice(at), out.length));
  return out;
}

function bareLinks(words: string, from: number): ReactNode[] {
  const out: ReactNode[] = [];
  let at = 0;
  for (const match of words.matchAll(BARE)) {
    out.push(bold(words.slice(at, match.index), `b${from + out.length}`));
    const href = match[1] ?? "";
    out.push(
      <Link key={`u${from + out.length}`} href={href}>
        {shortened(href)}
      </Link>,
    );
    at = (match.index ?? 0) + match[0].length;
  }
  out.push(bold(words.slice(at), `b${from + out.length}`));
  return out;
}

function bold(words: string, key: string): ReactNode {
  const parts = words.split(BOLD);
  // split with a capture group: every odd part is what sat between **.
  return (
    <Fragment key={key}>
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <strong key={i} className="font-medium text-ink">
            {italic(part)}
          </strong>
        ) : (
          <Fragment key={i}>{italic(part)}</Fragment>
        ),
      )}
    </Fragment>
  );
}

function italic(words: string): ReactNode[] {
  const out: ReactNode[] = [];
  let at = 0;
  for (const match of words.matchAll(ITALIC)) {
    out.push(words.slice(at, match.index));
    // The app's font has no italic face: slanted, as the recipient's mail app shows it.
    out.push(
      <em key={match.index} className="[font-synthesis:style]">
        {match[1] ?? match[2]}
      </em>,
    );
    at = (match.index ?? 0) + match[0].length;
  }
  out.push(words.slice(at));
  return out;
}

function Link({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      title={href}
      target="_blank"
      rel="noreferrer"
      className="text-ink underline decoration-hair underline-offset-[3px] hover:decoration-ink"
    >
      {children}
    </a>
  );
}

/** A link as it reads: its host and path, no `https://`, `www.` or what follows `?`, cut short. */
export function shortened(href: string): string {
  let shown: string;
  try {
    const url = new URL(href);
    shown = url.host.replace(/^www\./, "") + url.pathname.replace(/\/$/, "");
  } catch {
    shown = href.replace(/^https?:\/\//, "");
  }
  return shown.length > SHORT ? `${shown.slice(0, SHORT - 1)}…` : shown;
}
