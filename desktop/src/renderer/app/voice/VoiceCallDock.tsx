// Live two-way voice chat controls: docked right above the chat composer when viewing the session,
// and pinned as a compact floating pill bottom-right whenever the user navigates elsewhere.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { useId, useRef, useState } from "react";
import type {
  SpeechLanguageOption,
  SpeechView,
  SpeechVoiceOption,
  TeammateView,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { speechQuery } from "../../api/speech";
import { Icon } from "../../components/icon";
import { READ_COLUMN } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { usePopoverDismiss } from "../../lib/use-popover-dismiss";
import { cn } from "../../lib/utils";
import { VOICE_CALL_SPEEDS } from "../../lib/voice-call";
import { useNavigator } from "../../store/nav";
import {
  $voiceCall,
  type ActiveVoiceCall,
  dismissVoiceCallReceipt,
  endVoiceCall,
  startVoiceCall,
  toggleVoiceCallMute,
  updateVoiceCallSettings,
} from "../../store/voice-call";
import { TeammateAvatar } from "../teammates/TeammateAvatar";
import type { ComposerVoiceAction } from "../session/composer-controls";

const FALLBACK_LANGUAGES: readonly SpeechLanguageOption[] = [{ code: "auto", name: "Auto-detect" }];

const BAR_WEIGHTS = [0.55, 0.9, 1, 0.82, 0.5] as const;

const POPOVER_SELECT =
  "w-full min-w-0 cursor-pointer rounded-paper bg-paper-2 px-2.5 py-1.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)]";

function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function formatReceiptDuration(durationMs: number): string {
  const totalSeconds = Math.max(1, Math.round(durationMs / 1000));
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  if (mins === 0) return `${secs}s`;
  return secs === 0 ? `${mins}m` : `${mins}m ${secs}s`;
}

function formatSpeed(speed: number): string {
  return Number.isInteger(speed) ? `${speed.toFixed(1)}x` : `${speed}x`;
}

function formatVoiceName(voiceId: string, options: readonly SpeechVoiceOption[]): string {
  const matched = options.find((item) => item.id === voiceId);
  if (matched) return matched.name;
  const cleaned = voiceId
    .replace(/^aura-2-/, "")
    .replace(/-en$/, "")
    .replace(/^[a-z]{2}_/, "")
    .replace(/[-_]+/g, " ")
    .trim();
  if (!cleaned) return "Default";
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

function voicesForBackend(
  speech: SpeechView | undefined,
  backend: string,
  currentVoice: string,
): SpeechVoiceOption[] {
  const fromView =
    backend === "deepgram-aura-2"
      ? (speech?.tts?.cloud.voices ?? speech?.voices ?? [])
      : (speech?.tts?.local.voices ?? speech?.voices ?? []);
  const list = [...fromView];
  if (currentVoice && !list.some((item) => item.id === currentVoice)) {
    list.unshift({
      id: currentVoice,
      name: formatVoiceName(currentVoice, []),
      note: "",
    });
  }
  return list;
}

function backendBadgeLabel(backend: string): string | null {
  if (backend === "kokoro-82m-onnx" || backend === "tts-server") return "Local · Free";
  if (backend === "deepgram-aura-2") return "Cloud";
  return null;
}

function statusCopy(
  active: ActiveVoiceCall,
  voices: readonly SpeechVoiceOption[],
): { text: string; tone: "normal" | "warn" } {
  if (active.error) return { text: active.error, tone: "warn" };
  if (active.workSummary) return { text: `Working · ${active.workSummary}`, tone: "normal" };
  if (active.muted) return { text: "Muted · Can still reply", tone: "normal" };
  if (active.phase === "connecting") return { text: "Connecting…", tone: "normal" };
  if (active.phase === "thinking") return { text: "Thinking…", tone: "normal" };
  if (active.phase === "speaking") {
    const voiceLabel = formatVoiceName(active.voice, voices);
    const localTag =
      active.ttsBackend === "kokoro-82m-onnx" || active.ttsBackend === "tts-server"
        ? " (local)"
        : "";
    return {
      text: `Speaking · ${voiceLabel} ${formatSpeed(active.speed)}${localTag}`,
      tone: "normal",
    };
  }
  return { text: "Listening…", tone: "normal" };
}

function VoiceWaveform({
  level,
  phase,
  muted,
  compact = false,
}: {
  level: number;
  phase: ActiveVoiceCall["phase"];
  muted: boolean;
  compact?: boolean | undefined;
}) {
  const reduced = prefersReducedMotion();
  const maxPx = compact ? 14 : 18;
  const activeEnergy = muted
    ? 0
    : phase === "speaking" || phase === "listening"
      ? Math.max(level, phase === "speaking" ? 0.35 : 0.14)
      : phase === "thinking"
        ? 0.2
        : 0.1;

  return (
    <span
      aria-hidden="true"
      data-voice-waveform=""
      className={cn(
        "inline-flex flex-none items-center gap-[2.5px]",
        compact ? "h-4" : "h-5",
        muted && "opacity-40",
      )}
    >
      {BAR_WEIGHTS.map((weight, index) => {
        const scaled =
          muted || reduced ? 3 : Math.max(3, Math.round(maxPx * activeEnergy * weight));
        return (
          <span
            key={index}
            style={{ height: `${scaled}px` }}
            className="w-[2.5px] rounded-full bg-paper-2 transition-[height,opacity] duration-100"
          />
        );
      })}
    </span>
  );
}

function CallAvatar({ active, size }: { active: ActiveVoiceCall; size: "sm" | "md" }) {
  if (active.teammateId) {
    return (
      <TeammateAvatar name={active.agentName} color={active.avatarColor ?? undefined} size={size} />
    );
  }
  return (
    <span
      aria-hidden="true"
      className={cn(
        "grid flex-none place-items-center rounded-full bg-paper-2/14 text-paper-2",
        size === "sm" ? "size-5" : "size-6",
      )}
    >
      <Icon name="wave" size="xs" />
    </span>
  );
}

function VoiceSettingsPopover({
  active,
  speech,
  onClose,
}: {
  active: ActiveVoiceCall;
  speech: SpeechView | undefined;
  onClose: () => void;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const voiceSelectId = useId();
  const langSelectId = useId();
  const voices = voicesForBackend(speech, active.ttsBackend, active.voice);
  const languages =
    speech?.languages && speech.languages.length > 0 ? speech.languages : FALLBACK_LANGUAGES;
  const badge = backendBadgeLabel(active.ttsBackend);

  usePopoverDismiss(panelRef, onClose, "[data-voice-call-settings]");

  return (
    <div
      ref={panelRef}
      role="dialog"
      aria-label="Voice settings"
      data-voice-settings-popover=""
      className="absolute right-0 bottom-full z-40 mb-2 w-[264px] rounded-sheet bg-paper-2 p-3.5 text-ink shadow-pop"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <span className="text-meta font-medium text-ink">Voice settings</span>
        {badge && (
          <span className="rounded-full bg-paper-3 px-2 py-0.5 text-label font-medium text-ink-2">
            {badge}
          </span>
        )}
      </div>

      <div className="flex flex-col gap-3">
        {voices.length > 0 && (
          <div className="flex flex-col gap-1">
            <label htmlFor={voiceSelectId} className="text-label font-medium text-ink-3">
              Voice
            </label>
            <select
              id={voiceSelectId}
              aria-label="Voice"
              className={POPOVER_SELECT}
              value={active.voice || voices[0]?.id || ""}
              onChange={(event) => updateVoiceCallSettings({ voice: event.target.value })}
            >
              {voices.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.note ? `${option.name} · ${option.note}` : option.name}
                </option>
              ))}
            </select>
          </div>
        )}

        <div className="flex flex-col gap-1">
          <span className="text-label font-medium text-ink-3">Speed</span>
          <div className="grid grid-cols-4 gap-1" role="group" aria-label="Playback speed">
            {VOICE_CALL_SPEEDS.map((speed) => {
              const selected = Math.abs(active.speed - speed) < 0.01;
              return (
                <button
                  key={speed}
                  type="button"
                  data-raw="chip"
                  aria-pressed={selected}
                  onClick={() => updateVoiceCallSettings({ speed })}
                  className={cn(
                    "rounded-paper px-2 py-1 text-faint font-medium tabular-nums transition-colors",
                    selected
                      ? "bg-ink text-paper-2"
                      : "bg-paper text-ink-2 hover:bg-paper-3 hover:text-ink",
                  )}
                >
                  {formatSpeed(speed)}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor={langSelectId} className="text-label font-medium text-ink-3">
            Language
          </label>
          <select
            id={langSelectId}
            aria-label="Language"
            className={POPOVER_SELECT}
            value={active.language || "auto"}
            onChange={(event) => updateVoiceCallSettings({ language: event.target.value })}
          >
            {languages.map((option) => (
              <option key={option.code} value={option.code}>
                {option.name}
              </option>
            ))}
          </select>
        </div>
      </div>
    </div>
  );
}

/** Controller wired into the composer's morphing Send/Voice button. */
export function useSessionVoiceAction({
  sessionId,
  teammate,
  ensureSession,
}: {
  sessionId: string | null;
  teammate: TeammateView | null;
  ensureSession: () => Promise<string | null>;
}): ComposerVoiceAction {
  const engine = useEngine();
  const voiceState = useStore($voiceCall);
  const speech = useQuery(speechQuery(engine)).data;
  const [starting, setStarting] = useState(false);

  const active = Boolean(
    voiceState.active && sessionId && voiceState.active.sessionId === sessionId,
  );
  const label = teammate ? `Talk to ${teammate.name}` : "Talk live";
  const agentName = teammate?.name ?? "Atlas";

  const onToggle = () => {
    if (starting) return;
    if (active) {
      void endVoiceCall();
      return;
    }
    setStarting(true);
    const preferredVoice = speech?.tts?.voice || speech?.voice || undefined;
    const preferredLanguage = speech?.language || "auto";
    void attempt(
      startVoiceCall({
        engine,
        sessionId,
        ensureSession,
        teammateId: teammate?.id ?? null,
        agentName,
        avatarColor: teammate?.avatar_color ?? null,
        voice: preferredVoice,
        language: preferredLanguage,
      }),
    ).then((res) => {
      setStarting(false);
      if (!res.ok) {
        toast(res.error instanceof Error ? res.error.message : "Could not start live voice chat.");
      }
    });
  };

  return { label, active, starting, onToggle };
}

/** Live voice bar or post-session receipt docked above the composer (empty when idle). */
export function VoiceCallComposerDock({
  sessionId,
  centered = false,
}: {
  sessionId: string | null;
  centered?: boolean | undefined;
}) {
  const engine = useEngine();
  const voiceState = useStore($voiceCall);
  const speech = useQuery(speechQuery(engine)).data;
  const [settingsForCallId, setSettingsForCallId] = useState<string | null>(null);

  const activeHere =
    voiceState.active && sessionId && voiceState.active.sessionId === sessionId
      ? voiceState.active
      : null;
  const receipt = sessionId ? (voiceState.receipts[sessionId] ?? null) : null;
  const settingsOpen = activeHere !== null && settingsForCallId === activeHere.callId;

  const wrapperClass = centered ? "mb-2.5 w-full" : cn(READ_COLUMN, "mt-2 -mb-1");

  if (activeHere) {
    const voices = voicesForBackend(speech, activeHere.ttsBackend, activeHere.voice);
    const status = statusCopy(activeHere, voices);
    const waveLevel = Math.max(activeHere.inputLevel, activeHere.outputLevel);

    return (
      <div className={wrapperClass}>
        <div
          role="region"
          aria-label={`Live voice chat with ${activeHere.agentName}`}
          data-voice-call-bar=""
          className="relative flex flex-wrap items-center justify-between gap-2.5 rounded-sheet bg-ink px-3.5 py-2.5 text-paper-2 shadow-lift"
        >
          <div className="flex min-w-0 flex-1 items-center gap-2.5">
            <CallAvatar active={activeHere} size="md" />
            <div className="flex min-w-0 flex-1 flex-col">
              <div className="flex items-center gap-2">
                <span className="truncate text-meta font-medium text-paper-2">
                  {activeHere.agentName}
                </span>
                <span
                  data-voice-call-timer=""
                  className="font-mono text-label text-paper-2/65 tabular-nums"
                >
                  {formatClock(activeHere.elapsedSeconds)}
                </span>
                <span
                  aria-hidden="true"
                  className={cn(
                    "size-1.5 flex-none rounded-full",
                    activeHere.muted ? "bg-paper-2/35" : "animate-pulse bg-grow",
                  )}
                />
              </div>
              <span
                data-voice-call-status=""
                className={cn(
                  "truncate text-faint",
                  status.tone === "warn" ? "text-save" : "text-paper-2/75",
                )}
              >
                {status.text}
              </span>
            </div>
            <VoiceWaveform level={waveLevel} phase={activeHere.phase} muted={activeHere.muted} />
          </div>

          <div className="flex flex-none items-center gap-1.5">
            <Button
              type="button"
              variant={activeHere.muted ? "quiet" : "outline"}
              size="sm"
              aria-pressed={activeHere.muted}
              data-voice-call-mute=""
              onClick={toggleVoiceCallMute}
            >
              <Icon name="mic" size="xs" />
              {activeHere.muted ? "Unmute" : "Mute"}
            </Button>

            <Button
              type="button"
              variant={settingsOpen ? "quiet" : "outline"}
              size="sm"
              aria-expanded={settingsOpen}
              aria-haspopup="dialog"
              data-voice-call-settings=""
              onClick={() =>
                setSettingsForCallId((openId) =>
                  openId === activeHere.callId ? null : activeHere.callId,
                )
              }
            >
              <Icon name="wave" size="xs" />
              Voice
            </Button>

            <button
              type="button"
              data-raw="chip"
              data-voice-call-end=""
              aria-label="End voice chat"
              onClick={() => void endVoiceCall()}
              className="inline-flex h-[30px] items-center rounded-full bg-rec px-3 text-meta font-medium text-paper-2 transition-opacity hover:opacity-90"
            >
              End
            </button>
          </div>

          {settingsOpen && (
            <VoiceSettingsPopover
              active={activeHere}
              speech={speech}
              onClose={() => setSettingsForCallId(null)}
            />
          )}
        </div>
      </div>
    );
  }

  if (!receipt || !sessionId) return null;

  return (
    <div className={cn(wrapperClass, "flex items-center justify-start")}>
      <div
        data-voice-call-receipt=""
        className="flex min-w-0 items-center gap-1.5 rounded-full bg-paper px-2.5 py-1 text-faint text-ink-2 shadow-line"
      >
        <Icon name="wave" size="xs" className="flex-none text-ink-3" />
        <span className="truncate">
          Voice chat with {receipt.agentName} · {formatReceiptDuration(receipt.durationMs)}
        </span>
        <Button
          type="button"
          variant="faint"
          size="icon-xs"
          aria-label="Dismiss voice chat notice"
          onClick={() => dismissVoiceCallReceipt(sessionId)}
          className="-mr-1"
        >
          <Icon name="x" size="xs" />
        </Button>
      </div>
    </div>
  );
}

/** Compact floating pill pinned bottom-right when a live voice chat is running in another route. */
export function VoiceCallFloatingPill() {
  const voiceState = useStore($voiceCall);
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const active = voiceState.active;

  if (!active) return null;
  if (nav.section === "session" && nav.id === active.sessionId) return null;

  const waveLevel = Math.max(active.inputLevel, active.outputLevel);

  return (
    <aside
      aria-label={`Active voice chat with ${active.agentName}`}
      data-voice-call-pill=""
      className="fixed right-5 bottom-5 z-40 flex items-center gap-2.5 rounded-full bg-ink py-1.5 pr-2 pl-2.5 text-paper-2 shadow-pop"
    >
      <CallAvatar active={active} size="sm" />
      <div className="flex items-center gap-2">
        <span className="max-w-[140px] truncate text-meta font-medium text-paper-2">
          {active.agentName}
        </span>
        <span className="font-mono text-label text-paper-2/65 tabular-nums">
          {formatClock(active.elapsedSeconds)}
        </span>
      </div>

      <VoiceWaveform level={waveLevel} phase={active.phase} muted={active.muted} compact />

      <div className="flex items-center gap-1">
        <Button
          type="button"
          variant={active.muted ? "quiet" : "outline"}
          size="sm"
          aria-pressed={active.muted}
          data-voice-pill-mute=""
          onClick={toggleVoiceCallMute}
        >
          {active.muted ? "Unmute" : "Mute"}
        </Button>

        <Button
          type="button"
          variant="outline"
          size="sm"
          data-voice-pill-return=""
          onClick={() => navigator.go("session", { id: active.sessionId })}
        >
          Return
        </Button>

        <button
          type="button"
          data-raw="chip"
          data-voice-pill-end=""
          aria-label="End voice chat"
          onClick={() => void endVoiceCall()}
          className="inline-flex h-[30px] items-center rounded-full bg-rec px-3 text-meta font-medium text-paper-2 transition-opacity hover:opacity-90"
        >
          End
        </button>
      </div>
    </aside>
  );
}
