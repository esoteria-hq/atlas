// What a notification says its card needs, or that Atlas wrote first in a chat it came back to.
import type { NotificationKind } from "../contract/generated";

export const NEEDS: Record<NotificationKind, string> = {
  approval: "Needs your yes",
  question: "Needs your answer",
  stuck: "Paused",
  message: "Atlas wrote",
};
