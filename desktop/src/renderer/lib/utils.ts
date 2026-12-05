// cn: joins class names, a later Tailwind class winning over an earlier one (shadcn/ui's helper).
// The theme's own sizes, corners and shadows (app/main-window.css) are taught to tailwind-merge, so
// `text-faint` beside `text-ink-3` reads as a size beside a colour, not two colours.
import { type ClassValue, clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: [
        "hero",
        "page",
        "page-narrow",
        "title",
        "row",
        "lead",
        "body",
        "meta",
        "faint",
        "label",
      ],
      spacing: ["sheet"],
      radius: ["paper", "paper-2", "sheet", "inset"],
      shadow: ["lift", "pop", "sheet", "raise", "card", "line", "edge", "ask", "ask-lit"],
    },
  },
});

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
