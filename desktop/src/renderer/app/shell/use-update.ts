// The update as the rail's update card, the account menu, the too-old notice and Settings' Updates
// read it: the window's one update store (store/update.ts).
import { useStore } from "@nanostores/react";
import { dayKeyOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { useUpdateStore } from "../../store/update";
import { type UpdateFoot, updateFoot } from "./update-foot";

/** What a busy update key says. */
export const UPDATING = "Updating…";

/** How a build that can't update itself is replaced: a self-hosted Atlas's own install command
 * (scripts/install.sh) gets the newest app and engine; no setup link reached its user. */
export const reinstall = (selfHosted: boolean): string =>
  selfHosted
    ? "Run Atlas's install command again"
    : "Reinstall Atlas from the setup link Esoteria sent you";

export function useUpdateState() {
  return useStore(useUpdateStore().$state);
}

export function useInstallUpdate() {
  const store = useUpdateStore();
  const { busy, failure } = useStore(store.$install);
  return { busy, failure, install: store.install, check: store.check };
}

/** What the rail's foot shows of the update (`update-foot.ts`); read again each minute, so a
 * card put off until tomorrow comes back at midnight. */
export function useUpdateFoot(folded: boolean): UpdateFoot {
  const store = useUpdateStore();
  const state = useStore(store.$state);
  const told = useStore(store.$card);
  const today = dayKeyOf(useNow(60_000));
  return updateFoot({ state, told, today, folded });
}
