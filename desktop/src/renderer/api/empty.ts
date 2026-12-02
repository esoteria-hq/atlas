// The nothing server (see source-map.ts): what a group reads where nothing backs it, so its page
// shows its empty state and never invented people, and a change fails with the page saying
// Atlas couldn't.
import { dayKeyOf } from "../lib/time";
import type { Reads } from "./source-map";

/** A change no backend takes yet: it fails, and the page says Atlas couldn't. */
export const notYet = async (): Promise<never> => {
  throw new Error("Atlas can't change this here yet");
};

export const EMPTY: {
  meetings: Reads<"meetings">;
  routines: Reads<"routines">;
  documents: Reads<"documents">;
  reminders: Reads<"reminders">;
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
