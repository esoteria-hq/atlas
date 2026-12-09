// A session's menu in the rail: Rename, or Delete after "Delete this chat?".
// Ported from old Atlas apps/desktop/src/renderer/paper/shell/session-menu.tsx.
import { useState } from "react";
import type { SessionListEntry, SessionSetAreaParams } from "../../../contract/generated";
import { Icon, type IconName } from "../../components/icon";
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
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { useNavigator } from "../../store/nav";
import { deleteSession, useChatStores } from "./chat-context";
import { sessionName } from "./session-name";

type WorkAreaId = NonNullable<SessionSetAreaParams["area"]>;

const NO_AREA = "none";

const AREA_META: Record<WorkAreaId, { label: string; icon: IconName }> = {
  sales: { label: "Sales", icon: "sales" },
  marketing: { label: "Marketing", icon: "marketing" },
  finance: { label: "Finance", icon: "finance" },
  operations: { label: "Operations", icon: "ops" },
  make: { label: "Make", icon: "pen" },
};

const MENU_AREA_ORDER: readonly WorkAreaId[] = [
  "sales",
  "marketing",
  "finance",
  "operations",
  "make",
];

function isWorkArea(value: string): value is WorkAreaId {
  return Object.hasOwn(AREA_META, value);
}

export function SessionMenu({
  session,
  current,
  pinned = false,
  onTogglePin,
  onRename,
  open,
  onOpenChange,
}: {
  session: SessionListEntry;
  current: boolean;
  pinned?: boolean;
  onTogglePin?: () => void;
  onRename: () => void;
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
    if (!deleted) return;
    toast("Chat deleted.");
    if (current) navigator.go("home");
  };

  const pickArea = (value: string) => {
    const next = value === NO_AREA ? null : isWorkArea(value) ? value : null;
    if (next === (session.area ?? null)) return;
    stores.sessions.setArea(session.id, next);
  };

  return (
    <>
      <DropdownMenu open={open} onOpenChange={onOpenChange}>
        <DropdownMenuTrigger asChild>
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-y-0 right-0 w-px"
          />
        </DropdownMenuTrigger>
        <DropdownMenuContent
          aria-label={`${name}: more`}
          side="right"
          align="start"
          sideOffset={8}
          // Focus goes back to the row the user pressed, not to the hidden trigger.
          onCloseAutoFocus={(event) => event.preventDefault()}
        >
          {onTogglePin && (
            <DropdownMenuItem onSelect={onTogglePin}>
              <Icon name="pin" size="s" />
              {pinned ? "Unpin" : "Pin"}
            </DropdownMenuItem>
          )}
          <DropdownMenuItem onSelect={onRename}>
            <Icon name="pen" size="s" />
            Rename
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <div className="px-2.5 pt-1 pb-0.5 text-faint text-ink-3 select-none">Work area</div>
          <DropdownMenuRadioGroup value={session.area ?? NO_AREA} onValueChange={pickArea}>
            <DropdownMenuRadioItem value={NO_AREA}>No area</DropdownMenuRadioItem>
            {MENU_AREA_ORDER.map((id) => (
              <DropdownMenuRadioItem key={id} value={id} mark={AREA_META[id].icon}>
                {AREA_META[id].label}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
          <DropdownMenuSeparator />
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
