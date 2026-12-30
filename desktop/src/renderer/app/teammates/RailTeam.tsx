// Persistent Team section in the left rail: each teammate's mark, turning while they work,
// unread dot, waiting badge, context menu, hidden disclosure, and New Teammate trigger.
import { useStore } from "@nanostores/react";
import { useState } from "react";
import type { TeammateView } from "../../../contract/generated";
import {
  useDeleteTeammate,
  useSetPrimaryTeammate,
  useTeammates,
  useUpdateTeammate,
} from "../../api/teammates";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { WorkingDots } from "../../components/working-dots";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "../../components/ui/dialog";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { $voiceCall } from "../../store/voice-call";
import { useChatStores } from "../session/chat-context";
import { RenameField } from "../session/RenameField";
import { RailCount } from "../shell/RailRow";
import { NewTeammateDialog } from "./NewTeammateDialog";
import { TeammateAvatar } from "./TeammateAvatar";

export function RailTeam({
  folded,
  isUnread,
}: {
  folded: boolean;
  isUnread?: ((sessionId: string) => boolean) | undefined;
}) {
  const navigator = useNavigator();
  const stores = useChatStores();
  const nav = useStore(navigator.$nav);
  const openSessionId = useStore(stores.chat.$sessionId);
  const here = nav.section === "session" ? openSessionId : null;
  const { data: allTeammates = [] } = useTeammates({ includeHidden: true });
  const visible = allTeammates.filter((member) => !member.hidden);
  const hidden = allTeammates.filter((member) => member.hidden);
  const [collapsed, setCollapsed] = useState(false);
  const [showHidden, setShowHidden] = useState(false);
  const [adding, setAdding] = useState(false);

  const openTeammate = (member: TeammateView) => {
    navigator.go("session", { id: member.session_id });
  };

  if (folded) {
    return (
      <>
        <FoldedTeam
          teammates={visible}
          here={here}
          isUnread={isUnread}
          onAdd={() => setAdding(true)}
          onOpen={openTeammate}
        />
        <NewTeammateDialog open={adding} onOpenChange={setAdding} />
      </>
    );
  }

  return (
    <div data-rail-team="" className="flex flex-none flex-col pt-3">
      <div className="flex flex-none items-center pb-1.5 pl-2">
        <button
          type="button"
          data-raw="row"
          aria-expanded={!collapsed}
          onClick={() => setCollapsed((was) => !was)}
          className="inline-flex items-center gap-1 rounded-[6px] px-0.5 py-0.5 text-left outline-none hover:text-ink focus-visible:ring-2 focus-visible:ring-ink"
        >
          <Icon
            name={collapsed ? "chev" : "down"}
            size="xs"
            className="text-ink-4 transition-transform"
          />
          <span id="rail-team" className="label">
            Team
          </span>
        </button>
        <Button
          variant="ghost"
          size="icon-sm"
          className="ml-auto"
          aria-label="Add a teammate"
          title="New teammate"
          onClick={() => setAdding(true)}
        >
          <Icon name="plus" size="s" />
        </Button>
      </div>
      {!collapsed && (
        <div role="list" aria-labelledby="rail-team" className="flex flex-col gap-px">
          {visible.map((member) => (
            <TeammateRow
              key={member.id}
              teammate={member}
              current={member.session_id === here}
              unread={member.session_id !== here && (isUnread?.(member.session_id) ?? false)}
              onOpen={() => openTeammate(member)}
            />
          ))}
          {hidden.length > 0 && (
            <div className="mt-0.5 flex flex-col gap-px">
              <button
                type="button"
                data-raw="row"
                onClick={() => setShowHidden((was) => !was)}
                className="flex h-[26px] w-full items-center gap-1.5 rounded-lg px-2.5 text-left text-faint font-medium text-ink-3 hover:bg-paper-3 hover:text-ink"
              >
                <Icon name={showHidden ? "down" : "chev"} size="xs" />
                <span>Hidden · {hidden.length}</span>
              </button>
              {showHidden &&
                hidden.map((member) => (
                  <TeammateRow
                    key={member.id}
                    teammate={member}
                    current={member.session_id === here}
                    unread={member.session_id !== here && (isUnread?.(member.session_id) ?? false)}
                    muted
                    onOpen={() => openTeammate(member)}
                  />
                ))}
            </div>
          )}
        </div>
      )}
      <NewTeammateDialog open={adding} onOpenChange={setAdding} />
    </div>
  );
}

function TeammateRow({
  teammate,
  current,
  unread = false,
  muted = false,
  onOpen,
}: {
  teammate: TeammateView;
  current: boolean;
  unread?: boolean | undefined;
  muted?: boolean | undefined;
  onOpen: () => void;
}) {
  const navigator = useNavigator();
  const update = useUpdateTeammate();
  const setPrimary = useSetPrimaryTeammate();
  const remove = useDeleteTeammate();
  const [renaming, setRenaming] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const voiceCall = useStore($voiceCall);
  const onVoiceCall = Boolean(
    voiceCall.active && voiceCall.active.sessionId === teammate.session_id,
  );
  const waiting = teammate.waiting_count ?? 0;
  const codingCount = teammate.coding_count ?? 0;

  const commitRename = (nextName: string | null) => {
    setRenaming(false);
    const trimmed = (nextName ?? "").trim();
    if (!trimmed || trimmed === teammate.name) return;
    void update.mutateAsync({ id: teammate.id, name: trimmed }).catch((err: unknown) => {
      toast(err instanceof Error ? err.message : "Could not rename this teammate.");
    });
  };

  return (
    <div
      role="listitem"
      data-teammate-row={teammate.id}
      className="group/row relative flex items-center"
    >
      {renaming ? (
        <RenameField name={teammate.name} onDone={commitRename} />
      ) : (
        <button
          data-raw="tab"
          type="button"
          aria-label={
            onVoiceCall
              ? `${teammate.name}, live voice chat`
              : waiting > 0
                ? `${teammate.name}, ${waiting} waiting`
                : unread && !current
                  ? `${teammate.name}, unread`
                  : codingCount > 0
                    ? `${teammate.name}, coding`
                    : teammate.working
                      ? `${teammate.name}, working`
                      : teammate.name
          }
          aria-current={current ? "page" : undefined}
          onClick={onOpen}
          onContextMenu={(event) => {
            event.preventDefault();
            setMenuOpen(true);
          }}
          className={cn(
            "flex h-[31px] w-full min-w-0 items-center gap-2 rounded-lg px-2 text-left text-meta text-ink-2 transition-colors hover:bg-paper-3 hover:text-ink",
            "focus-visible:bg-paper-3 focus-visible:text-ink focus-visible:shadow-[inset_0_0_0_1px_var(--color-hair)] focus-visible:outline-none",
            current &&
              "bg-paper-2 text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:bg-paper-2",
            unread && !current && "text-ink",
            muted && "opacity-65",
          )}
        >
          <TeammateAvatar
            color={teammate.avatar_color}
            size="sm"
            bead={teammate.is_primary}
            working={Boolean(teammate.working) || codingCount > 0}
          />
          <span className="min-w-0 flex-1 truncate">
            {teammate.pinned && (
              <span aria-hidden="true" className="mr-1 text-ink-3">
                •
              </span>
            )}
            {teammate.name}
          </span>
          {onVoiceCall ? (
            <span
              data-teammate-voice-live=""
              aria-hidden="true"
              className="mr-1 size-2 flex-none animate-pulse rounded-full bg-[var(--color-rec)] group-hover/row:hidden"
            />
          ) : (
            <TeammateRowStatus
              working={Boolean(teammate.working)}
              coding={codingCount > 0}
              waiting={waiting}
              unread={unread && !current}
              hideOnHover
            />
          )}
        </button>
      )}
      {!renaming && (
        <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              data-raw="tile"
              aria-label={`More options for ${teammate.name}`}
              className={cn(
                "absolute right-1 grid size-6 place-items-center rounded-[6px] text-ink-3 opacity-0 transition-opacity hover:bg-paper-3 hover:text-ink focus-visible:opacity-100 group-hover/row:opacity-100",
                menuOpen && "opacity-100",
              )}
            >
              <span aria-hidden="true" className="text-[13px] leading-none">
                ···
              </span>
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent look="rail" side="right" align="start" className="w-[180px]">
            <DropdownMenuItem
              onSelect={() => {
                void update
                  .mutateAsync({ id: teammate.id, pinned: !teammate.pinned })
                  .catch(() => toast("Could not update pin state."));
              }}
            >
              {teammate.pinned ? "Unpin" : "Pin"}
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => setRenaming(true)}>Rename</DropdownMenuItem>
            {(!teammate.is_primary || teammate.hidden) && (
              <DropdownMenuItem
                onSelect={() => {
                  void update
                    .mutateAsync({ id: teammate.id, hidden: !teammate.hidden })
                    .catch(() => toast("Could not update sidebar visibility."));
                }}
              >
                {teammate.hidden ? "Show in sidebar" : "Hide from sidebar"}
              </DropdownMenuItem>
            )}
            {!teammate.is_primary && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  disabled={setPrimary.isPending}
                  onSelect={() => {
                    void setPrimary
                      .mutateAsync(teammate.id)
                      .then(() => toast(`${teammate.name} is now your Primary teammate.`))
                      .catch(() => toast("Could not update Primary teammate."));
                  }}
                >
                  Set as Primary
                </DropdownMenuItem>
                <DropdownMenuItem className="text-ink" onSelect={() => setConfirmDelete(true)}>
                  Delete
                </DropdownMenuItem>
              </>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
      <AlertDialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <AlertDialogContent>
          <AlertDialogTitle className="m-0 font-display text-[16px] font-medium text-ink">
            Delete {teammate.name}?
          </AlertDialogTitle>
          <AlertDialogDescription className="m-0 text-meta text-ink-2">
            This removes {teammate.name}, their chat history, and their private memory. Any routines
            owned by {teammate.name} will be unassigned.
          </AlertDialogDescription>
          <div className="mt-2 flex items-center justify-end gap-2">
            <AlertDialogCancel asChild>
              <Button type="button" variant="quiet">
                Cancel
              </Button>
            </AlertDialogCancel>
            <Button
              type="button"
              variant="deny"
              disabled={remove.isPending}
              onClick={() => {
                void remove
                  .mutateAsync(teammate.id)
                  .then(() => {
                    setConfirmDelete(false);
                    if (current) navigator.go("home");
                  })
                  .catch((err: unknown) => {
                    toast(err instanceof Error ? err.message : "Could not delete this teammate.");
                  });
              }}
            >
              Delete
            </Button>
          </div>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function FoldedTeam({
  teammates,
  here,
  isUnread,
  onAdd,
  onOpen,
}: {
  teammates: readonly TeammateView[];
  here: string | null;
  isUnread?: ((sessionId: string) => boolean) | undefined;
  onAdd: () => void;
  onOpen: (member: TeammateView) => void;
}) {
  const activeHere = teammates.some((member) => member.session_id === here);
  const totalWaiting = teammates.reduce((sum, member) => sum + (member.waiting_count ?? 0), 0);
  return (
    <div className="flex flex-none flex-col pt-2 [@media(max-height:674px)]:pt-1.5">
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button
            data-raw="tab"
            type="button"
            aria-label={totalWaiting > 0 ? `Team, ${totalWaiting} waiting` : "Team"}
            title="Team"
            data-rail-team-mark=""
            data-rail-here={activeHere ? "" : undefined}
            className={cn(
              "flex h-[31px] w-full items-center justify-center rounded-[10px] text-ink-2 transition-colors duration-150 [@media(max-height:760px)]:h-[29px] [@media(max-height:674px)]:h-7!",
              "hover:bg-ink/[0.045] hover:text-ink",
              activeHere && "bg-paper-2 text-ink shadow-(--shadow-sheet) hover:bg-paper-2",
            )}
          >
            <span className="relative inline-flex">
              <TeammateAvatar size="sm" bead />
              {totalWaiting > 0 && (
                <span className="absolute -top-[7px] left-[calc(100%-2px)] grid h-[16px] min-w-[16px] place-items-center rounded-full bg-ink px-1 text-[11px] leading-none font-medium text-paper-2 ring-2 ring-paper">
                  {totalWaiting}
                </span>
              )}
            </span>
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent look="rail" side="right" align="start" className="w-[220px]">
          <DropdownMenuItem onSelect={onAdd}>
            <Icon name="plus" size="s" />
            New teammate
          </DropdownMenuItem>
          {teammates.map((member) => {
            const memberCoding = (member.coding_count ?? 0) > 0;
            return (
              <DropdownMenuItem
                key={member.id}
                aria-current={member.session_id === here ? "page" : undefined}
                onSelect={() => onOpen(member)}
                className="min-w-0"
              >
                <TeammateAvatar
                  color={member.avatar_color}
                  size="xs"
                  bead={member.is_primary}
                  working={Boolean(member.working) || memberCoding}
                />
                <span className="min-w-0 flex-1 truncate">{member.name}</span>
                <TeammateRowStatus
                  working={Boolean(member.working)}
                  coding={memberCoding}
                  waiting={member.waiting_count ?? 0}
                  unread={member.session_id !== here && (isUnread?.(member.session_id) ?? false)}
                />
              </DropdownMenuItem>
            );
          })}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

function TeammateRowStatus({
  working,
  coding = false,
  waiting,
  unread,
  hideOnHover = false,
}: {
  working: boolean;
  coding?: boolean | undefined;
  waiting: number;
  unread: boolean;
  hideOnHover?: boolean | undefined;
}) {
  if (!working && !coding && waiting === 0 && !unread) return null;
  if (waiting > 0) {
    return (
      <span
        className={cn(
          "inline-flex flex-none items-center gap-1.5",
          hideOnHover && "group-hover/row:hidden",
        )}
      >
        {(working || coding) && (
          // Their mark turns while they work; with motion off, this says it instead.
          <span data-teammate-working-still="" className="hidden motion-reduce:inline-flex">
            <WorkingDots />
          </span>
        )}
        <RailCount tone="ink">{waiting}</RailCount>
      </span>
    );
  }
  if (coding) {
    return (
      <span
        data-teammate-coding=""
        data-working=""
        className={cn(
          "flex-none text-faint font-medium text-work",
          hideOnHover && "group-hover/row:hidden",
        )}
      >
        Coding
      </span>
    );
  }
  if (working) {
    return (
      <span
        className={cn(
          "mr-0.5 inline-flex flex-none items-center gap-1.5",
          hideOnHover && "group-hover/row:hidden",
        )}
      >
        {/* Their mark turns while they work; with motion off, this says it instead. */}
        <span data-teammate-working-still="" className="hidden motion-reduce:inline-flex">
          <WorkingDots />
        </span>
      </span>
    );
  }
  return (
    <span
      data-teammate-unread=""
      aria-hidden="true"
      className={cn(
        "mr-1 size-1.5 flex-none rounded-full bg-ink",
        hideOnHover && "group-hover/row:hidden",
      )}
    />
  );
}
