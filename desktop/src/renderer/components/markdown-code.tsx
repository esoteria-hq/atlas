// Syntax-highlighted fenced code block for Markdown with a language header and copy button.
import {
  Children,
  createContext,
  Fragment,
  isValidElement,
  type ReactNode,
  use,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  colourLines,
  normalizeCodeLanguage,
  peekColourLines,
  type CodeTheme,
  type Coloured,
} from "../lib/code-colours";
import { useTimer } from "../lib/timers";
import { useTheme } from "../store/theme";
import { MermaidDiagramBlock } from "./mermaid-diagram";
import { OpenUiBlock } from "./openui/OpenUiBlock";

const COPY_FEEDBACK_MS = 1800;
const STREAM_HIGHLIGHT_MS = 120;

/** True while the surrounding Markdown block is still receiving streamed deltas. */
export const MarkdownStreamingContext = createContext(false);

interface CodeElementInfo {
  className: string | undefined;
  text: string;
}

interface HighlightedResult {
  lang: string;
  theme: CodeTheme;
  text: string;
  lines: Coloured[][];
}

interface HighlightTarget {
  lang: string;
  theme: CodeTheme;
  text: string;
  streaming: boolean;
}

interface HighlightDisplay {
  lines: Coloured[][];
  tail: string;
}

function textOf(value: unknown): string {
  if (typeof value === "string") return value;
  if (typeof value === "number") return String(value);
  if (Array.isArray(value)) {
    const items: readonly unknown[] = value;
    return items.map(textOf).join("");
  }
  if (isValidElement(value)) {
    const props: unknown = value.props;
    if (typeof props === "object" && props !== null && "children" in props) {
      return textOf(props.children);
    }
  }
  return "";
}

function extractCodeInfo(node: ReactNode): CodeElementInfo {
  for (const item of Children.toArray(node)) {
    if (isValidElement(item) && item.type === "code") {
      const props: unknown = item.props;
      if (typeof props === "object" && props !== null) {
        const className =
          "className" in props && typeof props.className === "string" ? props.className : undefined;
        const text = "children" in props ? textOf(props.children) : "";
        return { className, text };
      }
      return { className: undefined, text: "" };
    }
  }
  return { className: undefined, text: textOf(node) };
}

function languageTokenFromClassName(className: string | undefined): string | undefined {
  if (!className) return undefined;
  for (const token of className.split(/\s+/)) {
    if (token.startsWith("language-")) {
      const raw = token.slice("language-".length);
      if (raw) return raw;
    }
  }
  return undefined;
}

function useHighlightedLines(
  shikiLang: string | null,
  text: string,
  theme: CodeTheme,
  streaming: boolean,
): HighlightDisplay | null {
  const cached = shikiLang && text ? peekColourLines(text, shikiLang, theme) : undefined;
  const [highlighted, setHighlighted] = useState<HighlightedResult | null>(null);
  const pendingTimer = useTimer();
  const cooldownTimer = useTimer();
  const latestRef = useRef<HighlightTarget | null>(null);
  const lastRunRef = useRef<{ lang: string; theme: CodeTheme; text: string } | null>(null);
  const wasStreamingRef = useRef(streaming);
  const mountedRef = useRef(true);
  const requestIdRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // eslint-disable-next-line effect-reads/no-restricted-syntax -- colours the code with Shiki asynchronously on demand: compute work, not a read
  useEffect(() => {
    const finishedStreaming = wasStreamingRef.current && !streaming;
    wasStreamingRef.current = streaming;

    if (!shikiLang || !text) {
      latestRef.current = null;
      pendingTimer.cancel();
      return;
    }

    if (cached) {
      pendingTimer.cancel();
      lastRunRef.current = { lang: shikiLang, theme, text };
      return;
    }

    const run = (target: HighlightTarget) => {
      const requestId = ++requestIdRef.current;
      lastRunRef.current = { lang: target.lang, theme: target.theme, text: target.text };
      cooldownTimer.start(STREAM_HIGHLIGHT_MS, () => undefined);
      void colourLines(target.text, target.lang, target.theme, {
        cache: !target.streaming,
      }).then(
        (lines) => {
          if (mountedRef.current && requestIdRef.current === requestId) {
            setHighlighted({
              lang: target.lang,
              theme: target.theme,
              text: target.text,
              lines,
            });
          }
        },
        () => undefined,
      );
    };

    const target: HighlightTarget = { lang: shikiLang, theme, text, streaming };
    latestRef.current = target;

    const lastRun = lastRunRef.current;
    const langOrThemeChanged =
      lastRun !== null && (lastRun.lang !== shikiLang || lastRun.theme !== theme);
    const alreadyCurrent =
      lastRun !== null &&
      lastRun.lang === shikiLang &&
      lastRun.theme === theme &&
      lastRun.text === text;

    if (alreadyCurrent && !finishedStreaming) return;

    if (!cooldownTimer.armed() || langOrThemeChanged || finishedStreaming) {
      pendingTimer.cancel();
      run(target);
      return;
    }

    if (!pendingTimer.armed()) {
      pendingTimer.start(STREAM_HIGHLIGHT_MS, () => {
        const next = latestRef.current;
        if (next) run(next);
      });
    }
  }, [shikiLang, text, theme, streaming, cached, pendingTimer, cooldownTimer]);

  if (!shikiLang || !text) return null;
  if (cached) return { lines: cached, tail: "" };
  if (!highlighted || highlighted.lang !== shikiLang) return null;
  if (highlighted.text === text) return { lines: highlighted.lines, tail: "" };
  if (highlighted.theme === theme && text.startsWith(highlighted.text)) {
    return { lines: highlighted.lines, tail: text.slice(highlighted.text.length) };
  }
  return null;
}

function HighlightedCode({ lines }: { lines: Coloured[][] }) {
  return lines.map((line, lineIndex) => (
    <Fragment key={lineIndex}>
      {lineIndex > 0 ? "\n" : null}
      {line.map((token, tokenIndex) => (
        <span
          key={tokenIndex}
          style={{
            color: token.color,
            fontStyle: token.italic ? "italic" : undefined,
            fontWeight: token.bold ? 700 : undefined,
          }}
        >
          {token.text}
        </span>
      ))}
    </Fragment>
  ));
}

function FencedCodeBlock({ className, text }: { className: string | undefined; text: string }) {
  const preRef = useRef<HTMLPreElement | null>(null);
  const timer = useTimer();
  const [copied, setCopied] = useState(false);
  const [wrapped, setWrapped] = useState(false);
  const { resolved } = useTheme();
  const streaming = use(MarkdownStreamingContext);

  const { shikiLang, displayLabel } = normalizeCodeLanguage(languageTokenFromClassName(className));
  const highlighted = useHighlightedLines(shikiLang, text, resolved, streaming);

  const copy = () => {
    const content = text || preRef.current?.textContent || "";
    if (!content || typeof navigator === "undefined" || !navigator.clipboard?.writeText) return;
    void navigator.clipboard.writeText(content).then(
      () => {
        setCopied(true);
        timer.start(COPY_FEEDBACK_MS, () => setCopied(false));
      },
      () => undefined,
    );
  };

  return (
    <div className="markdown-code">
      <div className="markdown-code-bar" data-copy-ignore="true">
        <span className="markdown-code-lang">{displayLabel ?? "code"}</span>
        <div className="markdown-code-actions">
          <button
            type="button"
            className="markdown-copy"
            aria-pressed={wrapped}
            aria-label={wrapped ? "Unwrap lines" : "Wrap lines"}
            onClick={() => setWrapped((was) => !was)}
          >
            {wrapped ? "Unwrap lines" : "Wrap lines"}
          </button>
          <button
            type="button"
            className="markdown-copy"
            data-copied={copied ? "true" : undefined}
            aria-label={copied ? "Copied code block" : "Copy code block"}
            onClick={copy}
          >
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
      </div>
      <pre
        ref={preRef}
        data-wrapped={wrapped ? "true" : undefined}
        className={wrapped ? "whitespace-pre-wrap break-words" : "whitespace-pre overflow-x-auto"}
      >
        <code className={className}>
          {highlighted ? (
            <>
              <HighlightedCode lines={highlighted.lines} />
              {highlighted.tail || null}
            </>
          ) : (
            text
          )}
        </code>
      </pre>
    </div>
  );
}

export function MarkdownCodeBlock({ children }: { children?: ReactNode }) {
  const { className, text } = extractCodeInfo(children);
  const streaming = use(MarkdownStreamingContext);
  const lang = languageTokenFromClassName(className)?.toLowerCase();
  if (lang === "mermaid") {
    return <MermaidDiagramBlock code={text} />;
  }
  if (lang === "openui" || lang === "openui-lang") {
    return <OpenUiBlock code={text} streaming={streaming} />;
  }
  return <FencedCodeBlock className={className} text={text} />;
}
