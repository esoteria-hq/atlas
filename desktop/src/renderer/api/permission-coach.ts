// Subscribes to the main process's floating permission-coach window state, keeps its frameless
// overlay surface transparent, and pre-renders a 2x Retina PNG drag preview pill.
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

/** Pre-renders a 176x88 (@2x Retina -> 88x44 pt) `[Atlas icon] [toggle-on]` pill as a PNG data
 * URL so `onDragStart` can hand it synchronously to Electron's `webContents.startDrag`. */
export function useDragPreviewPng(iconSrc: string): string | undefined {
  const [dataUrl, setDataUrl] = useState<string | undefined>(undefined);

  useEffect(() => {
    let cancelled = false;
    const img = new Image();
    img.onload = () => {
      if (cancelled) return;
      const canvas = document.createElement("canvas");
      canvas.width = 176;
      canvas.height = 88;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      const styles = getComputedStyle(document.documentElement);
      const ink = styles.getPropertyValue("--color-ink").trim();
      const paper = styles.getPropertyValue("--color-paper-2").trim();
      const done = styles.getPropertyValue("--color-done").trim();
      const hair = styles.getPropertyValue("--color-hair").trim();
      if (!ink || !paper || !done) return;
      ctx.save();
      ctx.beginPath();
      ctx.roundRect(2, 2, 172, 84, 28);
      ctx.fillStyle = ink;
      ctx.fill();
      if (hair) {
        ctx.lineWidth = 2;
        ctx.strokeStyle = hair;
        ctx.stroke();
      }

      ctx.beginPath();
      ctx.roundRect(20, 18, 52, 52, 12);
      ctx.clip();
      ctx.drawImage(img, 20, 18, 52, 52);
      ctx.restore();

      ctx.beginPath();
      ctx.roundRect(88, 26, 64, 36, 18);
      ctx.fillStyle = "rgba(255, 255, 255, 0.26)";
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "rgba(255, 255, 255, 0.36)";
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(134, 44, 13, 0, Math.PI * 2);
      ctx.fillStyle = paper;
      ctx.fill();

      try {
        setDataUrl(canvas.toDataURL("image/png"));
      } catch {
        // Fallback icon in main will be used.
      }
    };
    img.src = iconSrc;
    return () => {
      cancelled = true;
    };
  }, [iconSrc]);

  return dataUrl;
}
