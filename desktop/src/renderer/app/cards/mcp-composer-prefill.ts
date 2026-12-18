// Lightweight composer pre-fill bus for MCP App `ui/message` gestures: pre-fills the draft box
// without ever auto-sending.

export interface ComposerPrefillEvent {
  sessionId: string;
  text: string;
  from?: string;
}

type ComposerPrefillListener = (event: ComposerPrefillEvent) => void;

export const COMPOSER_PREFILL_MAX_LENGTH = 4_000;

const listeners = new Set<ComposerPrefillListener>();

/** Strips ASCII/C1 control characters (keeping tabs and newlines) and enforces length bounds. */
export function sanitizePrefillText(raw: string): string | null {
  const normalized = raw.replace(/\r\n?/g, "\n");
  let cleaned = "";
  for (let i = 0; i < normalized.length; i += 1) {
    const code = normalized.charCodeAt(i);
    if (
      code === 0x09 ||
      code === 0x0a ||
      (code >= 0x20 && code !== 0x7f && (code < 0x80 || code > 0x9f))
    ) {
      cleaned += normalized[i];
    }
  }
  const trimmed = cleaned.trim();
  if (!trimmed || trimmed.length > COMPOSER_PREFILL_MAX_LENGTH) return null;
  return trimmed;
}

/** Subscribe to MCP App composer pre-fill requests; returns an unsubscribe function. */
export function onComposerPrefill(listener: ComposerPrefillListener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Dispatch a sanitized composer pre-fill request (draft only, never auto-sent). */
export function requestComposerPrefill(sessionId: string, text: string, from?: string): boolean {
  const safe = sanitizePrefillText(text);
  if (!safe || !sessionId) return false;
  const event: ComposerPrefillEvent =
    from === undefined ? { sessionId, text: safe } : { sessionId, text: safe, from };
  for (const listener of [...listeners]) listener(event);
  return true;
}
