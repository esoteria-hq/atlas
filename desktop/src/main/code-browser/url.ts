// URL and bounds boundary validation for Atlas Code's embedded browser preview.
import type { CodeBrowserBounds } from "../../preload/edges/code-browser";
import { isRecord } from "../../shared/narrow";

const MAX_URL_LENGTH = 8_192;
const MIN_COORD = -10_000;
const MAX_COORD = 10_000;
const MAX_DIMENSION = 10_000;

/** Validates that a preview navigation target is a safe http or https URL. */
export function validatePreviewUrl(
  raw: unknown,
): { ok: true; url: string } | { ok: false; error: string } {
  if (typeof raw !== "string") {
    return { ok: false, error: "Preview URL must be a string." };
  }
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > MAX_URL_LENGTH || hasControlChar(trimmed)) {
    return { ok: false, error: "Enter a valid http or https URL." };
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return { ok: false, error: "Enter a valid http or https URL." };
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return { ok: false, error: "Only http and https URLs are allowed in the browser preview." };
  }
  return { ok: true, url: parsed.toString() };
}

/** Whether a subframe inside the preview view may navigate to `raw`. */
export function isAllowedFrameUrl(raw: string): boolean {
  if (raw === "about:blank") return true;
  return validatePreviewUrl(raw).ok;
}

/** Validates and clamps integer view bounds for a WebContentsView slot. */
export function sanitizeBounds(raw: unknown): CodeBrowserBounds | null {
  if (!isRecord(raw)) return null;
  const x = raw["x"];
  const y = raw["y"];
  const width = raw["width"];
  const height = raw["height"];
  if (
    typeof x !== "number" ||
    typeof y !== "number" ||
    typeof width !== "number" ||
    typeof height !== "number" ||
    !Number.isFinite(x) ||
    !Number.isFinite(y) ||
    !Number.isFinite(width) ||
    !Number.isFinite(height)
  ) {
    return null;
  }
  return {
    x: clampInt(x, MIN_COORD, MAX_COORD),
    y: clampInt(y, MIN_COORD, MAX_COORD),
    width: clampInt(width, 0, MAX_DIMENSION),
    height: clampInt(height, 0, MAX_DIMENSION),
  };
}

function hasControlChar(text: string): boolean {
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) return true;
  }
  return false;
}

function clampInt(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, Math.round(value)));
}
