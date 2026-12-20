// Send and Stop buttons for the session composer.
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";

export function SendKey({
  canStop,
  stopping,
  disabled,
  ready,
  onStop,
}: {
  canStop: boolean;
  stopping: boolean;
  disabled: boolean;
  ready: boolean;
  onStop: () => void;
}) {
  const showSend = !canStop || (ready && !stopping && !disabled);
  return (
    <>
      {canStop && (
        <Button
          type="button"
          variant={showSend ? "quiet" : "primary"}
          size="icon"
          aria-label={stopping ? "Stopping" : "Stop"}
          title={stopping ? "Stopping" : "Stop (Esc)"}
          disabled={stopping}
          onClick={(event) => {
            // A Stop that ends at once turns this key into Send before the click is done, which
            // would send the box.
            event.preventDefault();
            onStop();
          }}
        >
          <Icon name="stop" size="s" />
        </Button>
      )}
      {showSend && (
        <Button
          type="submit"
          variant={ready && !disabled ? "primary" : "ghost"}
          size="icon"
          aria-label="Send"
          title="Send"
          disabled={disabled}
        >
          <Icon name="up" size="s" />
        </Button>
      )}
    </>
  );
}
