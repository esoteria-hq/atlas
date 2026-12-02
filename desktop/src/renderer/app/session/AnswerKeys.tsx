// A finished answer's keys (old Atlas `.akeys`): Copy, the user's thumbs up or down on it, and Ask
// it again, which asks the user's last question again in place of the answer. Beside each message
// Atlas sent, they show while the user points at or tabs into it (Grok Bot's): Copy for that
// message, and on the last one the thumbs and Ask it again. Under a reply from before SendToUser,
// the newest answer's keys always show and an earlier one's while the user points at it.
import type { ReplyRating } from "../../../contract/generated";
import { CopyKey } from "../../components/copy-key";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

/** Ask it again, offered on the last answer while there is a question to ask again. */
export interface AskAgain {
  run: () => void;
  /** A run is going, or the session isn't ready. */
  disabled: boolean;
}

/** The rep's thumbs on an answer the engine has stored the question of. */
export interface Rating {
  value: ReplyRating | null;
  /** Rate it, or take the rating off with null. */
  set: (rating: ReplyRating | null) => void;
}

const THUMBS = [
  { rating: "up", label: "Good answer", icon: "thup" },
  { rating: "down", label: "Bad answer", icon: "thdn" },
] as const;

export function AnswerKeys({
  text,
  newest,
  rating,
  askAgain,
  beside = false,
}: {
  text: string;
  newest: boolean;
  /** Beside a message Atlas sent, which shows them itself while pointed at. */
  beside?: boolean;
  rating: Rating | null;
  askAgain: AskAgain | null;
}) {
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
      {text.trim() !== "" && <CopyKey text={text} />}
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
              // Pressing the one already pressed takes the rating off.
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
