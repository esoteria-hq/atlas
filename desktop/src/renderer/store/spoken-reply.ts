// A desktop press follows just the visible reply created by its own chat send.
import type { Hearing, WindowReply } from "../../preload/bridge";
import type { Chat, Reply } from "./chat";
import { useConversationTarget } from "./conversation";

function answerOf(reply: Reply): WindowReply {
  if (reply.status === "error") return { kind: "failed" };
  if (reply.status === "interrupted") return { kind: "interrupted" };
  const messages = reply.parts.flatMap((part) =>
    part.kind === "message" && !part.streaming ? [part.content] : [],
  );
  const last = reply.parts.at(-1);
  const text = (
    messages.length ? messages.join("\n\n") : last?.kind === "text" ? last.text : ""
  ).trim();
  return text ? { kind: "answer", text } : { kind: "done" };
}

/** Called synchronously after an accepted send. A queued message has no answer to follow yet. */
export function followSpokenReply(chat: Chat, follow: Hearing["follow"]): void {
  if (!follow) return;
  const started = chat.$chat.get().messages.at(-1);
  if (started?.role !== "atlas" || started.status !== "streaming") return;
  let release: (stop: boolean) => void = () => {};
  const answer = new Promise<WindowReply>((resolve) => {
    const finish = (reply: WindowReply) => {
      unsubscribe();
      resolve(reply);
    };
    const unsubscribe = chat.$chat.listen(({ messages }) => {
      const current = messages.at(-1);
      if (current?.role !== "atlas" || current.id !== started.id) finish({ kind: "interrupted" });
      else if (current.status !== "streaming") finish(answerOf(current));
    });
    release = (stop) => {
      const current = chat.$chat.get().messages.at(-1);
      finish({ kind: "interrupted" });
      if (
        stop &&
        current?.id === started.id &&
        current.role === "atlas" &&
        current.status === "streaming"
      )
        void chat.stop();
    };
  });
  follow(answer, release);
}

/** Words said over the open chat go into it as if typed, and the press follows the reply. */
export function useSpokenChat(chat: Chat): void {
  useConversationTarget("chat", (words, onScreen, follow) => {
    if (!chat.send(words, { onScreen })) return false;
    followSpokenReply(chat, follow);
    return true;
  });
}
