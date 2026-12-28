// Live two-way voice chat state shared across routes so navigating away keeps the call active
// and shows the bottom-right floating pill until the user returns or ends it.
import { atom } from "nanostores";
import type { VoiceCallStateKind } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { type Cancel, every } from "../lib/timers";
import {
  startVoiceCallConnection,
  type VoiceCallClientEvent,
  type VoiceCallConnection,
  type VoiceCallSettingsPatch,
} from "../lib/voice-call";

export interface ActiveVoiceCall {
  callId: string;
  sessionId: string;
  teammateId: string | null;
  agentName: string;
  avatarColor: string | null;
  phase: VoiceCallStateKind;
  muted: boolean;
  startedAt: number;
  elapsedSeconds: number;
  voice: string;
  speed: number;
  language: string;
  ttsBackend: string;
  inputLevel: number;
  outputLevel: number;
  workSummary: string | null;
  error: string | null;
}

interface VoiceCallReceipt {
  callId: string;
  sessionId: string;
  agentName: string;
  durationMs: number;
  endedAt: number;
}

interface VoiceCallStoreState {
  active: ActiveVoiceCall | null;
  receipts: Readonly<Record<string, VoiceCallReceipt>>;
}

const INITIAL_STATE: VoiceCallStoreState = {
  active: null,
  receipts: {},
};

export const $voiceCall = atom<VoiceCallStoreState>(INITIAL_STATE);

let activeConnection: VoiceCallConnection | null = null;
let stopTimer: Cancel | null = null;
let callGeneration = 0;

function clearRuntime(): void {
  stopTimer?.();
  stopTimer = null;
  activeConnection = null;
}

function omitReceipt(
  receipts: Readonly<Record<string, VoiceCallReceipt>>,
  sessionId: string,
): Record<string, VoiceCallReceipt> {
  return Object.fromEntries(Object.entries(receipts).filter(([key]) => key !== sessionId));
}

function updateActive(callId: string, patch: (current: ActiveVoiceCall) => ActiveVoiceCall): void {
  const state = $voiceCall.get();
  if (!state.active || state.active.callId !== callId) return;
  $voiceCall.set({ ...state, active: patch(state.active) });
}

function finishCall(
  callId: string,
  options: { durationMs?: number | undefined; recordReceipt: boolean },
): void {
  const state = $voiceCall.get();
  const current = state.active;
  if (!current || current.callId !== callId) return;
  clearRuntime();
  const elapsedMs = options.durationMs ?? Math.max(0, Date.now() - current.startedAt);
  const nextReceipts =
    options.recordReceipt && elapsedMs > 0
      ? {
          ...state.receipts,
          [current.sessionId]: {
            callId: current.callId,
            sessionId: current.sessionId,
            agentName: current.agentName,
            durationMs: elapsedMs,
            endedAt: Date.now(),
          },
        }
      : state.receipts;
  $voiceCall.set({ active: null, receipts: nextReceipts });
}

interface StartVoiceCallParams {
  engine: EngineClient;
  sessionId: string | null;
  ensureSession?: (() => Promise<string | null>) | undefined;
  teammateId?: string | null | undefined;
  agentName: string;
  avatarColor?: string | null | undefined;
  voice?: string | null | undefined;
  speed?: number | undefined;
  language?: string | null | undefined;
}

function friendlyStartError(error: unknown): string {
  if (error instanceof Error) {
    if (error.name === "NotAllowedError" || error.name === "SecurityError") {
      return "Microphone permission is blocked. Allow access and try again.";
    }
    if (error.message === "no_microphone") {
      return "No microphone found on this device.";
    }
    if (error.message && error.message !== "capture_cancelled") {
      return error.message;
    }
  }
  return "Could not start live voice chat.";
}

function applyClientEvent(callId: string, event: VoiceCallClientEvent): void {
  switch (event.kind) {
    case "ready": {
      const { ready } = event;
      updateActive(callId, (current) => ({
        ...current,
        teammateId: ready.teammate_id ?? current.teammateId,
        agentName: ready.agent_name || current.agentName,
        voice: ready.voice || current.voice,
        speed: typeof ready.speed === "number" ? ready.speed : current.speed,
        ttsBackend: ready.tts_backend || current.ttsBackend,
        error: null,
      }));
      break;
    }
    case "state": {
      const { state: phase } = event;
      updateActive(callId, (current) => ({
        ...current,
        phase,
        muted: phase === "muted" ? true : current.muted,
        error: phase === "speaking" || phase === "thinking" ? null : current.error,
      }));
      break;
    }
    case "work": {
      const { work } = event;
      updateActive(callId, (current) => ({
        ...current,
        workSummary: work.status === "started" ? work.summary || "Working in chat" : null,
      }));
      break;
    }
    case "error": {
      updateActive(callId, (current) => ({
        ...current,
        error: event.error.message || "Voice chat ran into an error.",
      }));
      break;
    }
    case "ended": {
      finishCall(callId, { durationMs: event.ended.duration_ms, recordReceipt: true });
      break;
    }
    case "close": {
      const current = $voiceCall.get().active;
      if (current?.callId === callId) {
        finishCall(callId, { recordReceipt: current.elapsedSeconds > 0 });
      }
      break;
    }
    case "input_level": {
      updateActive(callId, (current) =>
        Math.abs(current.inputLevel - event.level) < 0.02
          ? current
          : { ...current, inputLevel: event.level },
      );
      break;
    }
    case "output_level": {
      updateActive(callId, (current) =>
        Math.abs(current.outputLevel - event.level) < 0.02
          ? current
          : { ...current, outputLevel: event.level },
      );
      break;
    }
    case "interrupted":
      break;
  }
}

/** Start a live voice chat on a Teammate or Normal Chat session. Ends any existing call first. */
export async function startVoiceCall(params: StartVoiceCallParams): Promise<boolean> {
  if (activeConnection || $voiceCall.get().active) {
    await endVoiceCall();
  }

  const generation = ++callGeneration;
  const callId = crypto.randomUUID();
  const startedAt = Date.now();
  const initialVoice = params.voice?.trim() || "";
  const initialSpeed = params.speed ?? 1;
  const initialLanguage = params.language?.trim() || "auto";

  const activateSession = (resolvedSessionId: string) => {
    const prev = $voiceCall.get();
    $voiceCall.set({
      active: {
        callId,
        sessionId: resolvedSessionId,
        teammateId: params.teammateId ?? null,
        agentName: params.agentName,
        avatarColor: params.avatarColor ?? null,
        phase: "connecting",
        muted: false,
        startedAt,
        elapsedSeconds: 0,
        voice: initialVoice,
        speed: initialSpeed,
        language: initialLanguage,
        ttsBackend: "",
        inputLevel: 0,
        outputLevel: 0,
        workSummary: null,
        error: null,
      },
      receipts: omitReceipt(prev.receipts, resolvedSessionId),
    });

    stopTimer?.();
    stopTimer = every(1000, () => {
      updateActive(callId, (current) => ({
        ...current,
        elapsedSeconds: Math.max(0, Math.floor((Date.now() - current.startedAt) / 1000)),
      }));
    });
  };

  if (params.sessionId) {
    activateSession(params.sessionId);
  }

  try {
    const connection = await startVoiceCallConnection(
      params.engine,
      {
        callId,
        sessionId: params.sessionId,
        resolveSessionId: async () => {
          if (generation !== callGeneration) return null;
          const sid = (await params.ensureSession?.()) ?? null;
          if (!sid || generation !== callGeneration) return null;
          activateSession(sid);
          return sid;
        },
        voice: initialVoice || undefined,
        speed: initialSpeed,
        language: initialLanguage,
        greet: true,
      },
      (event) => applyClientEvent(callId, event),
    );

    if (generation !== callGeneration || $voiceCall.get().active?.callId !== callId) {
      connection.abort();
      return false;
    }
    activeConnection = connection;
    return true;
  } catch (error) {
    clearRuntime();
    if ($voiceCall.get().active?.callId === callId) {
      $voiceCall.set({ ...$voiceCall.get(), active: null });
    }
    throw new Error(friendlyStartError(error), { cause: error });
  }
}

export function toggleVoiceCallMute(): void {
  const current = $voiceCall.get().active;
  if (!current || !activeConnection) return;
  const nextMuted = !current.muted;
  activeConnection.setMuted(nextMuted);
  updateActive(current.callId, (item) => ({
    ...item,
    muted: nextMuted,
    phase: nextMuted ? "muted" : item.phase === "muted" ? "listening" : item.phase,
    inputLevel: nextMuted ? 0 : item.inputLevel,
  }));
}

export function updateVoiceCallSettings(patch: VoiceCallSettingsPatch): void {
  const current = $voiceCall.get().active;
  if (!current || !activeConnection) return;
  activeConnection.updateSettings(patch);
  updateActive(current.callId, (item) => ({
    ...item,
    ...(patch.voice !== undefined && patch.voice !== null ? { voice: patch.voice } : {}),
    ...(patch.speed !== undefined && patch.speed !== null ? { speed: patch.speed } : {}),
    ...(patch.language !== undefined && patch.language !== null
      ? { language: patch.language }
      : {}),
  }));
}

export function forwardTypedNoteToVoiceCall(sessionId: string, text: string): void {
  const current = $voiceCall.get().active;
  if (!current || !activeConnection || current.sessionId !== sessionId) return;
  activeConnection.sendText(text, false);
}

export async function endVoiceCall(): Promise<void> {
  const current = $voiceCall.get().active;
  const connection = activeConnection;
  callGeneration += 1;
  if (!current) {
    clearRuntime();
    return;
  }
  if (!connection) {
    finishCall(current.callId, { recordReceipt: false });
    return;
  }
  const receipt = await connection.end();
  finishCall(current.callId, {
    durationMs: receipt?.duration_ms,
    recordReceipt: true,
  });
}

export function dismissVoiceCallReceipt(sessionId: string): void {
  const state = $voiceCall.get();
  if (!(sessionId in state.receipts)) return;
  $voiceCall.set({ ...state, receipts: omitReceipt(state.receipts, sessionId) });
}

export function resetVoiceCallStore(): void {
  callGeneration += 1;
  activeConnection?.abort();
  clearRuntime();
  $voiceCall.set(INITIAL_STATE);
}
