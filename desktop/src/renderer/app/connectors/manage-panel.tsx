// The Manage panel's frame, worn by every connected app's Manage, and its Disconnect confirm.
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

export function ConfirmDisconnect({
  name,
  blocked,
  going = false,
  onKeep,
  onDisconnect,
  children,
}: {
  name: string;
  blocked: { why?: string } | null;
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
