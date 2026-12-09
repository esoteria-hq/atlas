// Empty fallback sources for preview scenes and renderer tests.
import type { RoutineSources } from "../../src/renderer/api/engine-routines";
import type { MeetingSources } from "../../src/renderer/api/live-meetings";
import type { AtlasSources } from "../../src/renderer/api/sources";
import { dayKeyOf } from "../../src/renderer/lib/time";

/** Empty fallback action for preview and test scenes. */
export const notYet = async (): Promise<never> => {
  throw new Error("Atlas can't change this here yet");
};

export const EMPTY: {
  meetings: MeetingSources;
  routines: RoutineSources;
  documents: Pick<AtlasSources, "documents" | "document" | "markDocumentRead">;
  reminders: Pick<AtlasSources, "reminders" | "setReminder" | "cancelReminder">;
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
