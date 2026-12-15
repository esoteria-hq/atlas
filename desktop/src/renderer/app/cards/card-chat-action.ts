// Chat dispatch and clipboard helpers shared by interactive info cards.
import { use } from "react";
import { toast } from "../../components/toast";
import { useBoxHandles } from "../session/box-handle";
import { ChatContext } from "../session/chat-context";

interface CardChatAction {
  sendPrompt(prompt: string, fallbackLabel?: string): void;
  copyText(text: string, label: string): void;
}

/** Sends a card follow-up prompt into the active chat, falling back to the message box. */
export function useCardChatAction(): CardChatAction {
  const stores = use(ChatContext);
  const box = useBoxHandles();

  const sendPrompt = (prompt: string, fallbackLabel?: string) => {
    const sent = stores?.chat.send(prompt) ?? false;
    if (sent) return;
    const placed = box?.put(prompt, fallbackLabel) ?? false;
    if (placed) {
      toast(fallbackLabel ? `${fallbackLabel} ready in chat box` : "Added to chat box");
      return;
    }
    toast("Could not send request right now");
  };

  const copyText = (text: string, label: string) => {
    const clipboard = globalThis.navigator?.clipboard;
    if (!clipboard?.writeText) {
      toast(label);
      return;
    }
    void clipboard.writeText(text).then(
      () => toast(label),
      () => toast("Could not copy to clipboard"),
    );
  };

  return { sendPrompt, copyText };
}

export const said = (...parts: (string | null | undefined)[]) => parts.filter(Boolean).join(" · ");

export const isDataImageUrl = (value: string) => value.startsWith("data:image/");
