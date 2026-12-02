// What a view is told to wear (FIX-SPEC-R6 S27): every style variable the MCP Apps spec names
// (SEP-1865, "Theming", McpUiStyleVariableKey), each read from the window's own tokens when the
// view starts, so a connected app's view sits on Atlas's paper in Atlas's ink. Plain values only:
// the main window is light, so there is no dark to describe and no `light-dark()`.
// Never handed to a view: a book's colour (Grow, Save), Atlas's working plum, Done, vermilion, or
// the brand face. A view is not Atlas, and the face's licence keeps its files off a third party's
// page (REDESIGN-INTERACTIVE section 11).

/** The spec's variable names, in its order (SEP-1865 draft as kept in refs-akash on 2026-11-10). */
export const STYLE_VARIABLE_KEYS = [
  "--color-background-primary",
  "--color-background-secondary",
  "--color-background-tertiary",
  "--color-background-inverse",
  "--color-background-ghost",
  "--color-background-info",
  "--color-background-danger",
  "--color-background-success",
  "--color-background-warning",
  "--color-background-disabled",
  "--color-text-primary",
  "--color-text-secondary",
  "--color-text-tertiary",
  "--color-text-inverse",
  "--color-text-info",
  "--color-text-danger",
  "--color-text-success",
  "--color-text-warning",
  "--color-text-disabled",
  "--color-text-ghost",
  "--color-border-primary",
  "--color-border-secondary",
  "--color-border-tertiary",
  "--color-border-inverse",
  "--color-border-ghost",
  "--color-border-info",
  "--color-border-danger",
  "--color-border-success",
  "--color-border-warning",
  "--color-border-disabled",
  "--color-ring-primary",
  "--color-ring-secondary",
  "--color-ring-inverse",
  "--color-ring-info",
  "--color-ring-danger",
  "--color-ring-success",
  "--color-ring-warning",
  "--font-sans",
  "--font-mono",
  "--font-weight-normal",
  "--font-weight-medium",
  "--font-weight-semibold",
  "--font-weight-bold",
  "--font-text-xs-size",
  "--font-text-sm-size",
  "--font-text-md-size",
  "--font-text-lg-size",
  "--font-heading-xs-size",
  "--font-heading-sm-size",
  "--font-heading-md-size",
  "--font-heading-lg-size",
  "--font-heading-xl-size",
  "--font-heading-2xl-size",
  "--font-heading-3xl-size",
  "--font-text-xs-line-height",
  "--font-text-sm-line-height",
  "--font-text-md-line-height",
  "--font-text-lg-line-height",
  "--font-heading-xs-line-height",
  "--font-heading-sm-line-height",
  "--font-heading-md-line-height",
  "--font-heading-lg-line-height",
  "--font-heading-xl-line-height",
  "--font-heading-2xl-line-height",
  "--font-heading-3xl-line-height",
  "--border-radius-xs",
  "--border-radius-sm",
  "--border-radius-md",
  "--border-radius-lg",
  "--border-radius-xl",
  "--border-radius-full",
  "--border-width-regular",
  "--shadow-hairline",
  "--shadow-sm",
  "--shadow-md",
  "--shadow-lg",
] as const;

export type StyleVariableKey = (typeof STYLE_VARIABLE_KEYS)[number];

/** Where a value comes from: one of the window's tokens, or a plain value. */
type Source = { token: string } | { plain: string };
const token = (name: string): Source => ({ token: name });
const plain = (value: string): Source => ({ plain: value });

const INK = token("--color-ink");
const PAPER_3 = token("--color-paper-3");
const HAIR = token("--color-hair");
const WARN = token("--color-warn");
const WARN_SOFT = token("--color-warn-soft");
// Fable 2026-11-13: a view's `danger` is the warning colour (something did not go); its `warning`
// is a caution, so it takes the second ink with no hue.
const CAUTION = token("--color-ink-2");

/** The one table: each spec name to the token it is read from. */
const TABLE: Record<StyleVariableKey, Source> = {
  "--color-background-primary": token("--color-paper-2"),
  "--color-background-secondary": token("--color-paper"),
  "--color-background-tertiary": PAPER_3,
  "--color-background-inverse": INK,
  "--color-background-ghost": plain("transparent"),
  "--color-background-info": PAPER_3,
  "--color-background-danger": WARN_SOFT,
  "--color-background-success": PAPER_3,
  "--color-background-warning": PAPER_3,
  "--color-background-disabled": PAPER_3,
  "--color-text-primary": INK,
  "--color-text-secondary": token("--color-ink-2"),
  "--color-text-tertiary": token("--color-ink-3"),
  "--color-text-inverse": token("--color-paper-2"),
  "--color-text-info": INK,
  "--color-text-danger": WARN,
  "--color-text-success": INK,
  "--color-text-warning": CAUTION,
  "--color-text-disabled": token("--color-ink-4"),
  "--color-text-ghost": token("--color-ink-3"),
  "--color-border-primary": HAIR,
  "--color-border-secondary": token("--color-hair-2"),
  "--color-border-tertiary": token("--color-hair-2"),
  "--color-border-inverse": INK,
  "--color-border-ghost": token("--color-hair-2"),
  "--color-border-info": HAIR,
  "--color-border-danger": WARN,
  "--color-border-success": HAIR,
  "--color-border-warning": CAUTION,
  "--color-border-disabled": token("--color-hair-2"),
  "--color-ring-primary": INK,
  "--color-ring-secondary": token("--color-ink-3"),
  "--color-ring-inverse": token("--color-paper-2"),
  "--color-ring-info": INK,
  "--color-ring-danger": WARN,
  "--color-ring-success": INK,
  "--color-ring-warning": CAUTION,
  "--font-sans": plain('system-ui, -apple-system, "Segoe UI", sans-serif'),
  "--font-mono": plain("ui-monospace, Menlo, monospace"),
  "--font-weight-normal": plain("400"),
  "--font-weight-medium": plain("500"),
  "--font-weight-semibold": plain("500"),
  "--font-weight-bold": plain("700"),
  // The window's type scale, the nearest step for each name.
  "--font-text-xs-size": token("--text-faint"),
  "--font-text-sm-size": token("--text-meta"),
  "--font-text-md-size": token("--text-body"),
  "--font-text-lg-size": token("--text-row"),
  "--font-heading-xs-size": token("--text-row"),
  "--font-heading-sm-size": token("--text-title"),
  "--font-heading-md-size": token("--text-page-narrow"),
  "--font-heading-lg-size": token("--text-page"),
  "--font-heading-xl-size": token("--text-page"),
  "--font-heading-2xl-size": token("--text-hero"),
  "--font-heading-3xl-size": token("--text-hero"),
  "--font-text-xs-line-height": plain("1.4"),
  "--font-text-sm-line-height": plain("1.45"),
  "--font-text-md-line-height": token("--text-body--line-height"),
  "--font-text-lg-line-height": token("--text-row--line-height"),
  "--font-heading-xs-line-height": token("--text-row--line-height"),
  "--font-heading-sm-line-height": token("--text-title--line-height"),
  "--font-heading-md-line-height": plain("1.2"),
  "--font-heading-lg-line-height": token("--text-page--line-height"),
  "--font-heading-xl-line-height": token("--text-page--line-height"),
  "--font-heading-2xl-line-height": token("--text-hero--line-height"),
  "--font-heading-3xl-line-height": token("--text-hero--line-height"),
  // The app's corner scale.
  "--border-radius-xs": plain("4px"),
  "--border-radius-sm": plain("6px"),
  "--border-radius-md": plain("10px"),
  "--border-radius-lg": plain("14px"),
  "--border-radius-xl": plain("16px"),
  "--border-radius-full": plain("9999px"),
  "--border-width-regular": plain("1px"),
  // The spec's smallest to largest shadow.
  "--shadow-hairline": token("--shadow-line"),
  "--shadow-sm": token("--shadow-sheet"),
  "--shadow-md": token("--shadow-raise"),
  "--shadow-lg": token("--shadow-pop"),
};

/** A token as the window computes it now: its value, with any `var()` inside it read too. */
export function windowToken(name: string, root: Element = document.documentElement): string {
  const style = getComputedStyle(root);
  const read = (each: string, depth: number): string => {
    const value = style.getPropertyValue(each).trim();
    if (depth > 4) return value;
    return value.replace(/var\((--[\w-]+)\)/g, (_, inner: string) => read(inner, depth + 1));
  };
  return read(name, 0);
}

/** Every spec variable with its value now, from `read` (the window's tokens by default). A token
 * the window does not define leaves its name out, so a view falls back to its own. */
export function viewTheme(
  read: (token: string) => string = windowToken,
): Partial<Record<StyleVariableKey, string>> {
  const out: Partial<Record<StyleVariableKey, string>> = {};
  for (const key of STYLE_VARIABLE_KEYS) {
    const source = TABLE[key];
    const value = "plain" in source ? source.plain : read(source.token);
    if (value) out[key] = value;
  }
  return out;
}
