// A finished answer's keys (old Atlas `.akeys`): Copy, the user's thumbs, and Ask it again.
import type { RefObject } from "react";
import type { ReplyRating } from "../../../contract/generated";
import { CopyKey } from "../../components/copy-key";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

export interface AskAgain {
  run: () => void;
  /** A run is going, or the session isn't ready. */
  disabled: boolean;
}

/** The user's thumbs on an answer the engine has stored the question of. */
export interface Rating {
  value: ReplyRating | null;
  /** Rate it, or take the rating off with null. */
  set: (rating: ReplyRating | null) => void;
}

const THUMBS = [
  { rating: "up", label: "Good answer", icon: "thup" },
  { rating: "down", label: "Bad answer", icon: "thdn" },
] as const;

/** The room the most keys take: Copy, Reply, both thumbs and Ask it again, each `icon-sm` (28px),
 * with the row's `gap-0.5` (2px) between them. */
export const WIDEST_KEYS = "w-[148px]";

export function AnswerKeys({
  text,
  newest,
  rating,
  askAgain,
  onQuote,
  beside = false,
  containerRef,
}: {
  text: string;
  newest: boolean;
  beside?: boolean;
  rating: Rating | null;
  askAgain: AskAgain | null;
  onQuote?: (() => void) | undefined;
  containerRef?: RefObject<HTMLElement | null> | undefined;
}) {
  const canQuote = Boolean(onQuote && text.trim() !== "");
  if (text.trim() === "" && !rating && !askAgain && !canQuote) return null;
  return (
    <div
      className={cn(
        "flex items-center gap-0.5",
        !beside && "-mt-1 -ml-1.5",
        !newest &&
          !beside &&
          "opacity-0 transition-opacity duration-150 group-focus-within/answer:opacity-100 group-hover/answer:opacity-100",
      )}
    >
      {text.trim() !== "" && <CopyKey text={text} rich containerRef={containerRef} />}
      {canQuote && (
        <Button variant="faint" size="icon-sm" aria-label="Reply" title="Reply" onClick={onQuote}>
          <Icon name="chat" size="xs" />
        </Button>
      )}
      {rating &&
        THUMBS.map((thumb) => {
          const pressed = rating.value === thumb.rating;
          return (
            <Button
              key={thumb.rating}
              variant="faint"
              size="icon-sm"
              aria-label={thumb.label}
              aria-pressed={pressed}
              title={thumb.label}
              onClick={() => rating.set(pressed ? null : thumb.rating)}
            >
              <Icon name={thumb.icon} size="xs" />
            </Button>
          );
        })}
      {askAgain && (
        <Button
          variant="faint"
          size="icon-sm"
          aria-label="Ask it again"
          title="Ask it again"
          disabled={askAgain.disabled}
          onClick={askAgain.run}
        >
          <Icon name="undo" size="xs" />
        </Button>
      )}
    </div>
  );
}
