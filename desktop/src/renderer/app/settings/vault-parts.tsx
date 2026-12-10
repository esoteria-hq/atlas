// Settings › Vault's shared parts: its query key, boxes typed one item a line, and the one way a
// change is made.
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Drawer } from "../../components/drawer";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { notSaved } from "./settings-parts";

import { VAULT_KEY } from "../../api/vault-reads";

export { VAULT_KEY };

export const VAULT_ROW = "flex flex-wrap items-start gap-x-3.5 gap-y-2 px-5 py-3";

export const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

export function useVaultWrite(onClose: () => void) {
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const run = async ({
    write,
    done,
    failed,
  }: {
    write: () => Promise<unknown>;
    done: string;
    failed?: string;
  }) => {
    setBusy(true);
    const written = await attempt(
      write().then(async () => {
        await queries.invalidateQueries({ queryKey: VAULT_KEY });
        toast(done);
        onClose();
      }),
    );
    if (!written.ok)
      toast(notSaved(written.error, failed !== undefined ? { otherwise: failed } : undefined));
    setBusy(false);
  };
  return { busy, run };
}

export function VaultDrawer({
  title,
  ready,
  write,
  done,
  onClose,
  children,
}: {
  title: string;
  ready: boolean;
  write: () => Promise<unknown>;
  done: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const offline = useOffline();
  const { busy, run } = useVaultWrite(onClose);
  return (
    <Drawer
      title={title}
      onClose={onClose}
      foot={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            disabled={offline || busy || !ready}
            onClick={() => void run({ write, done })}
          >
            Save
          </Button>
        </>
      }
    >
      {children}
    </Drawer>
  );
}
