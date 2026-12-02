// Not now, the one key that sets a card aside until the user's next morning off a chat: on an
// approval card, a stuck card, a question, a did-it-go-through card and a Secure Form alike, its
// title saying when the card comes back.
import { notNowWords } from "../../shared/card-outcome";
import { useRepZone } from "../api/settings";
import { useNow } from "../lib/use-now";
import { Button } from "./ui/button";

/** The key's word, and what is said to press it. */
export const NOT_NOW = "Not now";

export function NotNowKey({ disabled, onClick }: { disabled: boolean; onClick: () => void }) {
  const zone = useRepZone();
  const now = useNow(60_000);
  return (
    // Never a form's submit: a Secure Form keeps it beside its Submit.
    <Button
      type="button"
      size="sm"
      variant="ghost"
      // 16 px to the key after it, which throws the work away (Discard, Deny, Dismiss): a slip
      // there costs a draft.
      className="mr-2.5"
      disabled={disabled}
      title={notNowWords(now, zone)}
      onClick={onClick}
    >
      {NOT_NOW}
    </Button>
  );
}
