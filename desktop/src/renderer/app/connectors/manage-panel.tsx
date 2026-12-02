// The Manage panel's frame, worn by every connected app's Manage: a built-in app's
// (`ManageSheet`), a custom connector's (`CustomMcpManage`) and an app on this Mac's
// (`MacManage`). Its head: the mark, the name, and whether it reads, in red once it needs the user.
// Then its one line of what it is for, its groups, and its foot of keys, a red Disconnect last.
// Disconnecting asks first in `ConfirmDisconnect`, Keep it connected first.
import type { ReactNode } from "react";
import { Drawer } from "../../components/drawer";
import { Button } from "../../components/ui/button";
import { StatusWords } from "./connector-parts";

export function ManagePanel({
  title,
  mark,
  status,
  purpose,
  foot,
  onClose,
  children,
}: {
  title: string;
  mark: ReactNode;
  status: { words: string; lost: boolean };
  /** What it is for, unless it only says again what a group below says. */
  purpose?: string | null;
  foot: ReactNode;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <Drawer
      title={title}
      mark={mark}
      sub={
        <StatusWords lost={status.lost} className="text-meta">
          {status.words}
        </StatusWords>
      }
      onClose={onClose}
      foot={foot}
    >
      {purpose && <p className="m-0 text-body">{purpose}</p>}
      {children}
    </Drawer>
  );
}

/** The confirm: what stops, what goes and what stays (`children`), Keep it connected first. */
export function ConfirmDisconnect({
  name,
  blocked,
  going = false,
  onKeep,
  onDisconnect,
  children,
}: {
  name: string;
  /** Why Disconnect waits, if it does: Atlas hasn't answered, or it is already going. */
  blocked: { why?: string } | null;
  /** It is going now: keeping it is too late. */
  going?: boolean;
  onKeep: () => void;
  onDisconnect: () => void;
  children: ReactNode;
}) {
  return (
    <Drawer
      title={`Disconnect ${name}?`}
      onClose={onKeep}
      foot={
        <>
          <Button disabled={going} onClick={onKeep}>
            Keep it connected
          </Button>
          <Button
            variant="sever"
            disabled={blocked !== null}
            title={blocked?.why}
            onClick={onDisconnect}
          >
            Disconnect
          </Button>
        </>
      }
    >
      {children}
    </Drawer>
  );
}
