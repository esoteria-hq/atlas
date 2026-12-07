// Not now, the one key that sets a card aside until the user's next morning off a chat.
import { notNowWords } from "../../shared/card-outcome";
import { useRepZone } from "../api/settings";
import { useNow } from "../lib/use-now";
import { Button } from "./ui/button";

export const NOT_NOW = "Not now";

export function NotNowKey({ disabled, onClick }: { disabled: boolean; onClick: () => void }) {
  const zone = useRepZone();
  const now = useNow(60_000);
  return (
    <Button
      type="button"
      size="sm"
      variant="ghost"
      className="mr-2.5"
      disabled={disabled}
      title={notNowWords(now, zone)}
      onClick={onClick}
    >
      {NOT_NOW}
    </Button>
  );
}
