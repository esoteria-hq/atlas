// The ask frame, the paper box Home's ask and every page's ask share (ported from old Atlas
// apps/desktop/src/renderer/paper/prompt.tsx `AskParts`).
import { useComposeKey, useDictateKey } from "../lib/compose-key";
import { ComposeKeycaps } from "./say";
import type { FormEvent, ReactNode } from "react";
import { useKeysHealth } from "../lib/use-keys-health";
import { onLinux } from "../lib/platform";
import { cn } from "../lib/utils";
import { Icon } from "./icon";
import { OrbSeat } from "./orb/OrbSeat";
import { Button } from "./ui/button";
import { Keycap } from "./ui/keycap";

export function AskFrame({
  onSubmit,
  ring = false,
  above,
  seat = true,
  children,
}: {
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  /** A page's box, in its ring at rest. */
  ring?: boolean;
  /** Over the field, inside the box: the files on the message. */
  above?: ReactNode;
  /** False in a window over the page, which leaves the orb in the page's own box. */
  seat?: boolean;
  children: ReactNode;
}) {
  return (
    <form
      onSubmit={onSubmit}
      autoComplete="off"
      className={cn(
        "group/ask flex w-full flex-col rounded-[18px] bg-paper-2 transition-shadow duration-200",
        ring ? "shadow-(--shadow-ask-lit)" : "shadow-(--shadow-ask)",
        "field-raise",
      )}
    >
      {above}
      <div className={cn("flex min-h-[54px] items-end gap-2 p-[7px]", !seat && "pl-3.5")}>
        {seat && <OrbSeat />}
        {children}
      </div>
    </form>
  );
}

/**
 * The send key once there are words; until then the Compose key itself, so the box says speaking is
 * the first way in. */
export function AskSend({
  ready,
  label,
  rest = true,
  busy = false,
}: {
  ready: boolean;
  label: string;
  /** Print the Compose key at rest; false where the page prints the keycaps once already. */
  rest?: boolean;
  /** What was asked is on its way (the files on the message going first): pressed again, nothing. */
  busy?: boolean;
}) {
  if (!ready) return <VoiceKeysHint rest={rest} />;
  return (
    <Button
      type="submit"
      variant="primary"
      size="icon-lg"
      aria-label={label}
      title={label}
      disabled={busy}
    >
      <Icon name="up" size="s" />
    </Button>
  );
}

const HINT = "mb-[7px] flex-none items-center gap-1 self-end pr-1.5 text-faint text-ink-3";

/** The voice keys in an empty box: the Compose key at rest, the Dictate key once the user is in the
 * field (the Compose key throughout on the web). Without `rest` the Compose key is left out;
 * without `said` its keys stand alone. */
export function VoiceKeysHint({
  rest = true,
  said = true,
}: { rest?: boolean; said?: boolean } = {}) {
  const composeKey = useComposeKey();
  const trouble = useKeysHealth().trouble;
  const dictateKey = useDictateKey();
  const dictate = trouble && !onLinux() ? null : dictateKey;
  return (
    <>
      {rest && composeKey && (
        <span
          className={cn(HINT, "flex", dictate && "group-focus-within/ask:hidden")}
          title={`${composeKey.how} ${composeKey.name} and say it`}
        >
          <Icon name="mic" size="s" className="mr-0.5 text-ink-2" />
          <span className="sr-only">{composeKey.how}</span>
          <ComposeKeycaps />
          {said && (
            <span className="sr-only" aria-hidden="true">
              and say it
            </span>
          )}
          <span className="sr-only">and speak, or type and press Return</span>
        </span>
      )}
      {dictate && (
        <span
          className={cn(HINT, "hidden group-focus-within/ask:flex")}
          title={`${dictate.how} ${dictate.name} to dictate`}
        >
          <Icon name="wave" size="s" className="mr-0.5 text-ink-2" />
          <span className="sr-only">{dictate.how}</span>
          {dictate.caps.map((cap) => (
            <Keycap key={cap}>{cap}</Keycap>
          ))}
          <span className="sr-only">to dictate</span>
        </span>
      )}
    </>
  );
}
