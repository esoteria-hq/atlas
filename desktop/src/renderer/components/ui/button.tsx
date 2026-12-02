// The one button: shadcn/ui's Button (new-york-v4, without asChild) wearing the brand v5 pill
// keys from paper.css. Variants name the key's job, not its colour.
import { cva, type VariantProps } from "class-variance-authority";
import type * as React from "react";
import { useLayoutEffect, useRef } from "react";
import { cn } from "@renderer/lib/utils";

const buttonVariants = cva("btn [&_svg]:pointer-events-none [&_svg]:shrink-0", {
  variants: {
    variant: {
      /** Solid ink: the page's main action. */
      primary: "btn-primary",
      /** White with a hairline edge: Continue with Google or Microsoft, as their own guides draw it. */
      provider: "btn-provider",
      /** A yes that wins money: ink with a cobalt dot. */
      yes: "btn-yes",
      /** A yes that saves money: ink with an oxblood dot. */
      save: "btn-yes btn-save",
      /** A paper key beside a primary one. */
      quiet: "btn-quiet",
      /** A paper key that keeps its soft ink when touched: an offer waiting aside until wanted
       * (Show the Screen). */
      soft: "btn-quiet btn-soft",
      /** A start at a line's size: chalk with no edge until touched (the start key, small). */
      start: "btn-quiet btn-start",
      /** Flat until touched. */
      ghost: "btn-ghost",
      /** Flat in the faintest ink: a small key beside a line, a message or a file (copy, edit,
       * take it off); pressed (`aria-pressed`), it takes full ink. */
      faint: "btn-ghost btn-faint",
      /** Faint words a little lower than a small key, taking a paper wash and full ink when
       * touched: a chat's key for its earlier messages. */
      wash: "btn-wash",
      /** A card's Deny: ink ghost text; the verb says it (R24 retired the outline). Disconnect, the
       * one destructive key in red, is `sever`. */
      deny: "btn-deny btn-ghost",
      /** Ends a connection (Connectors' Disconnect): the warning's red with a faint red edge. */
      sever: "btn-ghost btn-sever",
      /** A card's decline (Discard, Deny, the engine's own no): ghost text in the third ink, ink
       * on hover and focus, so it never reads as the same weight as Not now beside it (R26). */
      decline: "btn-ghost btn-decline",
      /** No surface of its own; takes its context's ink (a card revision's Undo). */
      plain: "btn-plain",
      /** No surface, an outline in its context's ink: a key on the ink toast (its Undo). */
      outline: "btn-plain btn-outline",
      /** Words in a sentence that act: underlined, the sentence's size, no padding. */
      link: "btn-plain btn-link",
      /** Names what a menu shows, its chevron after: a box with small corners in its context's
       * ink, the type of a line beside it (the side pane's Showing). */
      picker: "btn-picker",
    },
    size: {
      default: "",
      sm: "btn-sm",
      /** A key that stands alone as a screen's way on (Continue with Google). */
      lg: "btn-lg",
      icon: "btn-icon",
      /** 40px: the ask box's send, beside a field of its height. */
      "icon-lg": "btn-icon btn-icon-lg",
      "icon-sm": "btn-icon btn-icon-sm",
      /** Drawn 24px, pressed across 28px: a file chip's take-off. */
      "icon-xs": "btn-icon btn-icon-xs",
    },
  },
  defaultVariants: {
    variant: "quiet",
    size: "default",
  },
});

function Button({
  className,
  variant = "quiet",
  size = "default",
  keepWidth = false,
  ref: given,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    /** A key whose label changes while it works ("Send" to "Sending…"): it keeps its resting
     * width, read once as it first draws, so its neighbours never move (R26). */
    keepWidth?: boolean;
  }) {
  const own = useRef<HTMLButtonElement | null>(null);
  useLayoutEffect(() => {
    const key = own.current;
    if (!keepWidth || !key) return;
    const width = key.getBoundingClientRect().width;
    if (width > 0) key.style.minWidth = `${Math.ceil(width)}px`;
    // Once, at rest: the label it starts with is the one it keeps the room of.
  }, [keepWidth]);
  const ref = (node: HTMLButtonElement | null) => {
    own.current = node;
    if (typeof given === "function") given(node);
    else if (given) given.current = node;
  };
  return (
    <button
      ref={ref}
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  );
}

export { Button, buttonVariants };
