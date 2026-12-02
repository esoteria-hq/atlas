// Whether a Mac's traffic lights sit over the top of the rail: on a Mac, unless full screen took
// them away. The rail's brand moves aside for them and their column drags the window.
import { useEffect, useState } from "react";

export function useTrafficLights(): boolean {
  const mac = window.atlas.platform === "darwin";
  const [fullScreen, setFullScreen] = useState(false);
  // eslint-disable-next-line effect-reads/no-restricted-syntax -- reads full screen, then follows main's event for it: one value main pushes
  useEffect(() => {
    if (!mac) return;
    let live = true;
    // A failed ask leaves the lights where a Mac's window has them.
    window.atlas.mainWindow
      .isFullScreen()
      .then((now) => {
        if (live) setFullScreen(now);
      })
      .catch(() => undefined);
    const off = window.atlas.mainWindow.onFullScreen(setFullScreen);
    return () => {
      live = false;
      off();
    };
  }, [mac]);
  return mac && !fullScreen;
}
