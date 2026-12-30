// How much of its model's context a chat fills, for the ring beside its box.
import type { CodeSessionView } from "../../../contract/generated";
import type { TranscriptMessage } from "../../store/chat-transcript";
import type { ChatContextUsage } from "./ComposerUsageRing";

const FALLBACK_SYSTEM_PROMPT_TOKENS = 8_000;

/** Model context window budget in tokens for estimating context-ring fill. */
export function contextBudgetForModel(model?: string | null): number {
  const lower = (model ?? "").trim().toLowerCase();
  if (!lower) return 200_000;
  if (lower.includes("gpt-6.2") || lower.includes("sol")) return 500_000;
  if (lower.includes("luna") || lower.includes("gpt-6")) return 512_000;
  if (lower.includes("deepseek") || lower.includes("kimi")) return 1_000_000;
  if (lower.includes("gemini-2") || lower.includes("gemini-3") || lower.includes("gemini-1.5"))
    return 1_000_000;
  return lower.includes("gpt-5") || lower.includes("gpt-4.1") ? 400_000 : 200_000;
}

function jsonCharCount(value: unknown): number {
  try {
    return JSON.stringify(value).length;
  } catch {
    return 0;
  }
}

function messageChars(message: TranscriptMessage): number {
  if (message.role === "rep") {
    return message.text.length + message.files.reduce((sum, file) => sum + file.name.length, 0);
  }
  let chars = 0;
  if (message.thoughtDetails && message.thoughtDetails.length > 0) {
    for (const entry of message.thoughtDetails) chars += (entry.detail ?? entry.text).length;
  } else if (message.thoughts.length > 0) {
    for (const entry of message.thoughts) chars += entry.length;
  } else if (message.thought) chars += message.thought.length;
  for (const part of message.parts) {
    switch (part.kind) {
      case "text":
        chars += part.text.length;
        break;
      case "message":
        chars += part.content.length;
        break;
      case "correction":
        chars += part.text.length;
        break;
      case "approval":
        chars += part.card.summary.length;
        break;
      case "tool": {
        chars += part.name.length + part.summary.length + jsonCharCount(part.arguments);
        const detail = part.detail;
        if (detail?.kind === "edit" || detail?.kind === "write")
          chars += detail.path.length + (detail.diff?.length ?? 0);
        else if (detail?.kind === "shell" || detail?.kind === "script")
          chars += Math.max(part.output?.length ?? 0, detail.output?.length ?? 0);
        else if (detail?.kind === "advisor") chars += detail.output?.length ?? 0;
        else if (detail?.kind === "read") chars += detail.path.length;
        else if (detail?.kind === "task")
          chars += (detail.description?.length ?? 0) + (detail.worktree_summary?.length ?? 0);
        else if (part.output) chars += part.output.length;
        break;
      }
      case "ai_change":
      case "info_cards":
      case "screen_request":
        break;
    }
  }
  return chars;
}

/** Estimated tokens and share of the model's context window (0..99) used by this chat, preferring
 * the latest engine-reported input token count and falling back to transcript length. */
export function estimateContextUsage(
  messages: readonly TranscriptMessage[],
  model?: string | null,
  lastInputTokens: number | null = null,
): ChatContextUsage {
  const budgetTokens = contextBudgetForModel(model);
  if (messages.length === 0) return { usedTokens: 0, budgetTokens, percent: 0, measured: false };

  const hasMeasured = (lastInputTokens ?? 0) > 0;
  let tokens: number;
  if (hasMeasured) {
    let trailingChars = 0;
    const last = messages.at(-1);
    if (last?.role === "atlas" && last.status === "streaming") {
      trailingChars += messageChars(last);
      const prev = messages.at(-2);
      if (prev?.role === "rep") trailingChars += messageChars(prev);
    } else if (last?.role === "rep") {
      trailingChars += messageChars(last);
    }
    tokens = (lastInputTokens ?? 0) + trailingChars / 4;
  } else {
    let totalChars = 0;
    for (const message of messages) totalChars += messageChars(message);
    tokens = FALLBACK_SYSTEM_PROMPT_TOKENS + totalChars / 4;
  }

  const hasActivity =
    hasMeasured ||
    messages.some(
      (message) =>
        (message.role === "rep" && message.text.trim().length > 0) ||
        (message.role === "atlas" &&
          (message.parts.length > 0 ||
            Boolean(message.thought) ||
            Boolean(message.thoughts?.length))),
    );
  if (!hasActivity) return { usedTokens: 0, budgetTokens, percent: 0, measured: false };
  const usedTokens = Math.max(1, Math.round(tokens));
  const percent = Math.min(99, Math.max(1, Math.round((usedTokens / budgetTokens) * 100)));
  return { usedTokens, budgetTokens, percent, measured: hasMeasured };
}

/** Share of the model's context the chat fills (0..99), preferring the latest engine-reported
 * input token count and falling back to an estimate across all transcript parts. */
export function contextUsedPercent(
  messages: readonly TranscriptMessage[],
  codeSession?: CodeSessionView | null,
  fallbackModel?: string | null,
  lastInputTokens: number | null = null,
): number {
  return estimateContextUsage(
    messages,
    codeSession?.model_override || fallbackModel,
    lastInputTokens,
  ).percent;
}
