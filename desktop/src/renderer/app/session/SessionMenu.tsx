// A session's menu in the rail (old Atlas apps/desktop/src/renderer/paper/shell/session-menu.tsx):
// Rename, or Delete after "Delete this chat?". No key of its own shows on the row: it opens on the
// row's double-click, right-click, or its menu key / Shift-F10 (developer, 2026-11-04, as Claude's). The question stays up, its Delete key waiting, until
// the engine has answered; deleting the session open takes the rep Home.
import { useState } from "react";
import type { SessionListEntry } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "../../components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { useNavigator } from "../../store/nav";
import { deleteSession, useChatStores } from "./chat-context";
import { sessionName } from "./session-name";

export function SessionMenu({
  session,
  current,
  onRename,
  open,
  onOpenChange,
}: {
  session: SessionListEntry;
  /** The session on the Session page now: deleting it goes Home. */
  current: boolean;
  onRename: () => void;
  /** Opened by the row (double-click, right-click, its menu key), never by a key of its own. */
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const stores = useChatStores();
  const navigator = useNavigator();
  const [asking, setAsking] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const name = sessionName(session);

  const remove = async () => {
    setDeleting(true);
    const deleted = await deleteSession(stores, session.id);
    setDeleting(false);
    setAsking(false);
    // A refusal says why in a toast (RailSessions).
    if (!deleted) return;
    toast("Chat deleted.");
    if (current) navigator.go("home");
  };

  return (
    <>
      <DropdownMenu open={open} onOpenChange={onOpenChange}>
        {/* Where the menu opens from: a point at the row's right edge, nothing to see or press. */}
        <DropdownMenuTrigger asChild>
          <span
            aria-hidden="true"
            className="pointer-events-none absolute right-2 bottom-0 size-px"
          />
        </DropdownMenuTrigger>
        <DropdownMenuContent
          aria-label={`${name}: more`}
          align="end"
          // Focus goes back to the row, which the user pressed, not to the hidden point.
          onCloseAutoFocus={(event) => event.preventDefault()}
        >
          <DropdownMenuItem onSelect={onRename}>
            <Icon name="pen" size="s" />
            Rename
          </DropdownMenuItem>
          <DropdownMenuItem variant="deny" onSelect={() => setAsking(true)}>
            <Icon name="trash" size="s" />
            Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <AlertDialog open={asking} onOpenChange={(open) => !deleting && setAsking(open)}>
        <AlertDialogContent>
          <AlertDialogTitle className="m-0 text-title">Delete this chat?</AlertDialogTitle>
          <AlertDialogDescription className="m-0 text-faint text-ink-3">
            “{name}” and everything said in it go for good.
          </AlertDialogDescription>
          <div className="mt-1.5 flex justify-end gap-2">
            <AlertDialogCancel asChild>
              <Button variant="quiet">Keep it</Button>
            </AlertDialogCancel>
            <Button variant="deny" disabled={deleting} onClick={() => void remove()}>
              Delete chat
            </Button>
          </div>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
