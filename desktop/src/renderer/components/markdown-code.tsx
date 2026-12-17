// Syntax-highlighted fenced code block for Markdown with a language header and copy button.
import {
  Children,
  Fragment,
  isValidElement,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  colourLines,
  normalizeCodeLanguage,
  type CodeTheme,
  type Coloured,
} from "../lib/code-colours";
import { useTimer } from "../lib/timers";
import { useTheme } from "../store/theme";
import { MermaidDiagramBlock } from "./mermaid-diagram";

const COPY_FEEDBACK_MS = 1800;

interface CodeElementInfo {
  className: string | undefined;
  text: string;
}

interface HighlightedResult {
  key: string;
  lines: Coloured[][];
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
): Coloured[][] | null {
  const key = shikiLang && text ? `${theme}:${shikiLang}:${text}` : null;
  const [highlighted, setHighlighted] = useState<HighlightedResult | null>(null);

  // eslint-disable-next-line effect-reads/no-restricted-syntax -- colours the code with Shiki asynchronously on demand: compute work, not a read
  useEffect(() => {
    if (!shikiLang || !text || !key) return;
    let current = true;
    void colourLines(text, shikiLang, theme).then(
      (lines) => {
        if (current) setHighlighted({ key, lines });
      },
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [key, shikiLang, text, theme]);

  return key && highlighted?.key === key ? highlighted.lines : null;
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
  const { resolved } = useTheme();

  const { shikiLang, displayLabel } = normalizeCodeLanguage(languageTokenFromClassName(className));
  const highlighted = useHighlightedLines(shikiLang, text, resolved);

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
      <pre ref={preRef}>
        <code className={className}>
          {highlighted ? <HighlightedCode lines={highlighted} /> : text}
        </code>
      </pre>
    </div>
  );
}

export function MarkdownCodeBlock({ children }: { children?: ReactNode }) {
  const { className, text } = extractCodeInfo(children);
  if (languageTokenFromClassName(className)?.toLowerCase() === "mermaid") {
    return <MermaidDiagramBlock code={text} />;
  }
  return <FencedCodeBlock className={className} text={text} />;
}
