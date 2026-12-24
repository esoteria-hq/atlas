// A finished answer's keys (old Atlas `.akeys`): Copy, the user's thumbs, Ask it again, and More.
import { useStore } from "@nanostores/react";
import { type RefObject, use } from "react";
import type { ReplyRating } from "../../../contract/generated";
import { EngineContext } from "../../api/engine-context";
import { CopyKey } from "../../components/copy-key";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { cn } from "../../lib/utils";
import {
  $dictationActive,
  $readAloud,
  startReadAloud,
  stopReadAloud,
} from "../../store/read-aloud";
import { $voiceCall } from "../../store/voice-call";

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

/** The room the most keys take: Copy, Reply, both thumbs, Ask it again and More, each `icon-sm`
 * (28px), with the row's `gap-0.5` (2px) between them. */
export const WIDEST_KEYS = "w-[178px]";

export function AnswerKeys({
  text,
  newest,
  rating,
  askAgain,
  onQuote,
  readAloudId,
  beside = false,
  containerRef,
}: {
  text: string;
  newest: boolean;
  beside?: boolean;
  rating: Rating | null;
  askAgain: AskAgain | null;
  onQuote?: (() => void) | undefined;
  readAloudId?: string | undefined;
  containerRef?: RefObject<HTMLElement | null> | undefined;
}) {
  const engine = use(EngineContext);
  const readAloud = useStore($readAloud);
  const voiceCall = useStore($voiceCall);
  const dictationActive = useStore($dictationActive);

  const hasWords = text.trim() !== "";
  const canQuote = Boolean(onQuote && hasWords);
  const canReadAloud = Boolean(readAloudId && engine && hasWords);
  const isReadingThis = Boolean(
    readAloudId && readAloud.status !== "idle" && readAloud.targetId === readAloudId,
  );
  const voiceBusy = voiceCall.active !== null || dictationActive > 0;

  if (!hasWords && !rating && !askAgain && !canQuote && !canReadAloud) return null;
  return (
    <div
      className={cn(
        "flex items-center gap-0.5",
        !beside && "-mt-1 -ml-1.5",
        !newest &&
          !beside &&
          !isReadingThis &&
          "opacity-0 transition-opacity duration-150 group-focus-within/answer:opacity-100 group-hover/answer:opacity-100",
      )}
    >
      {hasWords && <CopyKey text={text} rich containerRef={containerRef} />}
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
      {canReadAloud && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              variant="faint"
              size="icon-sm"
              aria-label="More actions"
              aria-pressed={isReadingThis || undefined}
              title="More actions"
            >
              <Icon name="more" size="xs" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            {isReadingThis ? (
              <DropdownMenuItem mark="stop" onSelect={() => stopReadAloud()}>
                Stop reading
              </DropdownMenuItem>
            ) : voiceBusy ? (
              <>
                <DropdownMenuItem mark="wave" disabled>
                  Read aloud
                </DropdownMenuItem>
                <DropdownMenuItem variant="quiet" disabled>
                  Can&apos;t read aloud during a call or dictation
                </DropdownMenuItem>
              </>
            ) : (
              <DropdownMenuItem
                mark="wave"
                onSelect={() => {
                  if (engine && readAloudId) void startReadAloud(engine, readAloudId, text);
                }}
              >
                Read aloud
              </DropdownMenuItem>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </div>
  );
}
