// The ask frame (old Atlas apps/desktop/src/renderer/paper/prompt.tsx `AskParts`): the paper box
// Home's ask and every page's ask share. The orb (or nothing, where a page already shows Atlas),
// a + key where the box takes files (their chips over the row), the field, then the send key,
// which lights once there are words. The foot box at a page's end
// wears the one teal ring at rest; every frame inks its edge while the rep is in it.
import { useComposeKey, useDictateKey } from "../lib/compose-key";
import { ComposeKeycaps } from "./say";
import type { FormEvent, ReactNode } from "react";
import { useKeysHealth } from "../lib/use-keys-health";
import { onLinux } from "../lib/platform";
import { cn } from "../lib/utils";
import { Icon } from "./icon";
import { Orb } from "./orb/Orb";
import { Button } from "./ui/button";
import { Keycap } from "./ui/keycap";

export function AskFrame({
  onSubmit,
  orb = false,
  ring = false,
  above,
  attach,
  children,
}: {
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  /** Draw Atlas's orb before the field. */
  orb?: boolean;
  /** The foot box's teal ring at rest. */
  ring?: boolean;
  /** Over the field, inside the box: the files on the message. */
  above?: ReactNode;
  /** The + key, first in the row, the box's edge drawn in to it as the chat's box does. */
  attach?: ReactNode;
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
      <div
        className={cn(
          "flex min-h-[54px] items-end gap-2 py-[7px] pr-[7px]",
          attach ? "pl-[7px]" : "pl-3.5",
        )}
      >
        {orb && (
          <span className="mb-[5px] block size-[30px] flex-none self-end">
            <Orb size={30} />
          </span>
        )}
        {attach}
        {children}
      </div>
    </form>
  );
}

/** The send key once there are words; until then, the Compose key itself, so the box says that
 * speaking is the first way in (brand v5, voice first: hold the rep's Compose key and say it). */
export function AskSend({
  ready,
  label,
  rest = true,
  busy = false,
}: {
  ready: boolean;
  label: string;
  /** Print the Compose key at rest; false where the page prints the keycaps once already (Home's
   * door line, R41). */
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

/** The voice keys in an empty box, inside a `group/ask` form: the Compose key at rest ("Hold ⌥
 * Space and say it"), the Dictate key once the user is in the field ("Hold fn to dictate"). On the
 * web, which has no Dictate key, the Compose key shows throughout. Without `rest` the Compose key
 * is left out (the page prints it once beside the box); without `said` its keys stand alone (the
 * page says "and say it" once already, as a new chat's invitation does). */
export function VoiceKeysHint({
  rest = true,
  said = true,
}: { rest?: boolean; said?: boolean } = {}) {
  const composeKey = useComposeKey();
  // While the keys are in trouble fn can't be heard: the box never offers "Hold fn to dictate"
  // under a line that says so; the Compose key, as a tap, stays (R119, D10). Linux is never told
  // of its trouble, and offers the backup Dictate is on there.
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
          <span className="mr-1 max-[640px]:hidden">{composeKey.how}</span>
          <ComposeKeycaps />
          {said && (
            <span className="ml-1 max-[640px]:hidden" aria-hidden="true">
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
          <span className="mr-1 max-[640px]:hidden">{dictate.how}</span>
          {dictate.caps.map((cap) => (
            <Keycap key={cap}>{cap}</Keycap>
          ))}
          <span className="ml-1">to dictate</span>
        </span>
      )}
    </>
  );
}
