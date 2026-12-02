// Settings › Vault's shared parts: the Vault's query key, boxes typed one item a line, and the one
// way a Vault change is made from a drawer or dialog (write, refresh the list, say so, close).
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

/** One saved login or entry, in its kind's box: what it holds, then its keys. */
export const VAULT_ROW = "flex flex-wrap items-start gap-x-3.5 gap-y-2 px-5 py-3";

/** A box typed one item a line, as its items: each trimmed, blank lines dropped. */
export const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

/** One change to the Vault. `run` is `busy` while it writes; a write that lands refreshes the
 * Vault's list, toasts `done` and closes; one that fails toasts `failed` and stays open. */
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
    if (!written.ok) toast(notSaved(written.error, { otherwise: failed }));
    setBusy(false);
  };
  return { busy, run };
}

/** The drawer a Vault entry is added or edited in: Save is open while online and `ready`. */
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
