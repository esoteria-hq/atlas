// What a notification says its card needs (GLOSSARY: Notification), or that Atlas wrote first in a
// chat it came back to (a Comeback); shown before the heading.
import type { NotificationKind } from "../contract/generated";

export const NEEDS: Record<NotificationKind, string> = {
  approval: "Needs your yes",
  question: "Needs your answer",
  stuck: "Paused",
  message: "Atlas wrote",
};
