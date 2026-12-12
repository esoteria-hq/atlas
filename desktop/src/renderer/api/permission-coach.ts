// Subscribes to the main process's floating permission-coach window state and marks the
// frameless overlay surface transparent.
import { useEffect, useState } from "react";
import type { CoachView } from "../../preload/permission-coach";

export function usePermissionCoachView(): CoachView | null {
  const [view, setView] = useState<CoachView | null>(null);

  useEffect(() => {
    document.documentElement.style.background = "transparent";
    document.body.style.background = "transparent";
    document.body.style.overflow = "hidden";
    const api = window.atlas?.permissionCoach;
    if (!api) return;
    const stop = api.onView(setView);
    api.ready?.();
    return stop;
  }, []);

  return view;
}
