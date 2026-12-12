// The update as the rail's card, the account menu, the too-old notice and Settings' Updates read
// it.
import { useStore } from "@nanostores/react";
import { dayKeyOf } from "../../lib/time";
import { useDelayedTrue } from "../../lib/timers";
import { useNow } from "../../lib/use-now";
import { useEngineUpdate } from "../../store/self-hosting";
import { useUpdateStore } from "../../store/update";
import { type UpdateFoot, updateFoot } from "./update-foot";

export const UPDATING = "Updating…";
export const MOVE_TO_APPLICATIONS_COPY = "Move Atlas to Applications to update";
export const WAITING_COPY = "Waiting for active work to finish…";
export const RESTARTING_WHEN_IDLE_COPY = "Restarting once current work finishes…";
export const SHOW_ENGINE_UPDATING_AFTER_MS = 2_000;

export const reinstall = (selfHosted: boolean): string =>
  selfHosted
    ? "Run Atlas's install command again"
    : "Reinstall Atlas from the setup link esoteria sent you";

export function useUpdateState() {
  return useStore(useUpdateStore().$state);
}

export function useInstallUpdate() {
  const store = useUpdateStore();
  const { busy, stopping, moving, failure } = useStore(store.$install);
  return {
    busy,
    stopping,
    moving,
    failure,
    install: store.install,
    stopAndInstall: store.stopAndInstall,
    moveToApplications: store.moveToApplications,
    check: store.check,
    setChannel: store.setChannel,
  };
}

export function useUpdateFoot(folded: boolean): UpdateFoot {
  const store = useUpdateStore();
  const state = useStore(store.$state);
  const told = useStore(store.$card);
  const engine = useEngineUpdate();
  const showEngineUpdating = useDelayedTrue(
    engine.phase === "running",
    SHOW_ENGINE_UPDATING_AFTER_MS,
  );
  const today = dayKeyOf(useNow(60_000));
  return updateFoot({ state, told, today, folded, engine, showEngineUpdating });
}
