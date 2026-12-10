// Empty fallback sources for preview scenes and renderer tests.
import type { ChatApi } from "../../src/renderer/api/chat-engine";
import type { DocumentsApi } from "../../src/renderer/api/documents";
import type { MeetingsApi } from "../../src/renderer/api/meetings";
import type { RemindersApi } from "../../src/renderer/api/person";
import type { RoutinesApi } from "../../src/renderer/api/routines";
import { dayKeyOf } from "../../src/renderer/lib/time";

/** Empty fallback action for preview and test scenes. */
export const notYet = async (): Promise<never> => {
  throw new Error("Atlas can't change this here yet");
};

export const EMPTY: {
  meetings: MeetingsApi;
  pageAsks: Pick<
    ChatApi,
    "askAboutPage" | "suggestAsks" | "reportSuggestions" | "keptConversation"
  >;
  routines: RoutinesApi;
  documents: DocumentsApi;
  reminders: RemindersApi;
} = {
  meetings: {
    meetings: async () => null,
    meeting: async () => null,
    renameMeeting: notYet,
    renameSpeaker: notYet,
    rewriteWriteUp: notYet,
    undoRewrite: notYet,
    tellAtlas: null,
    rateWriteUp: notYet,
  },
  pageAsks: {
    askAboutPage: null,
    suggestAsks: null,
    reportSuggestions: null,
    keptConversation: async () => [],
  },
  routines: {
    routines: async () => ({ routines: [] }),
    setRoutineOn: notYet,
    deleteRoutine: notYet,
    restoreRoutine: notYet,
    runRoutine: notYet,
    readRoutine: notYet,
    saveRoutine: notYet,
    routineSuggestions: async () => [],
    addSuggestion: notYet,
    dismissSuggestion: notYet,
    restoreSuggestion: notYet,
  },
  documents: {
    documents: async () => ({
      documents: [],
      today: dayKeyOf(new Date()),
      counts: { today: 0, unread: 0 },
    }),
    document: async () => null,
    markDocumentRead: async () => new Date().toISOString(),
  },
  reminders: {
    reminders: async () => [],
    setReminder: notYet,
    cancelReminder: notYet,
  },
};
