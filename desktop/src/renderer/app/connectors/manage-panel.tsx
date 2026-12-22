// The Manage panel's frame, worn by every connected app's Manage, and its Disconnect confirm.
import type { ReactNode } from "react";
import { Modal } from "../../components/modal";
import { Button } from "../../components/ui/button";
import { StatusWords } from "./connector-parts";
import type { ConnectionStatus } from "./connector-words";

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
  status: ConnectionStatus;
  purpose?: string | null;
  foot: ReactNode;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <Modal
      title={title}
      mark={mark}
      sub={<StatusWords status={status} className="text-meta" />}
      onClose={onClose}
      foot={foot}
    >
      {purpose && <p className="m-0 text-body">{purpose}</p>}
      {children}
    </Modal>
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
    <Modal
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
    </Modal>
  );
}
