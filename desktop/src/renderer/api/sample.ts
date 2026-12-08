// The sample server (see source-map.ts): a believable user's world by group, never in a packaged
// build.
import { sampleDocument, sampleDocuments, sampleMarkRead } from "./sample-documents";
import {
  sampleFile,
  sampleFileBytes,
  sampleFilePdf,
  sampleFileSheets,
  sampleFileText,
  sampleSaveFileToDrive,
} from "./sample-files";
import {
  sampleMeeting,
  sampleRateWriteUp,
  sampleRenameMeeting,
  sampleRenameSpeaker,
  sampleRewriteWriteUp,
  sampleTellAtlas,
  sampleUndoRewrite,
} from "./sample-meeting";
import { sampleMeetings } from "./sample-meetings";
import { sampleAskAboutPage, sampleKeptConversation } from "./sample-page-ask";
import { sampleCancelReminder, sampleReminders, sampleSetReminder } from "./sample-person";
import {
  sampleAddSuggestion,
  sampleDeleteRoutine,
  sampleDismissSuggestion,
  sampleReadRoutine,
  sampleRestoreRoutine,
  sampleRestoreSuggestion,
  sampleRoutines,
  sampleRoutineSuggestions,
  sampleRunRoutine,
  sampleSaveRoutine,
  sampleSetRoutineOn,
} from "./sample-routines";
import {
  sampleAtlasBalance,
  sampleAtlasMailboxes,
  sampleDevices,
  sampleTimeZone,
  sampleExportData,
  sampleForgetEverything,
  sampleSetMorningBrief,
  sampleSettings,
  sampleSignOut,
} from "./sample-settings";
import { notYet } from "./empty";
import { onThisMac } from "./mac-file-sources";
import type { Reads } from "./source-map";

export const SAMPLES: {
  meetings: Reads<"meetings">;
  account: Reads<"account">;
  files: Reads<"files">;
  routines: Reads<"routines">;
  documents: Reads<"documents">;
  reminders: Reads<"reminders">;
} = {
  meetings: {
    meetings: sampleMeetings,
    meeting: sampleMeeting,
    renameMeeting: sampleRenameMeeting,
    renameSpeaker: sampleRenameSpeaker,
    rewriteWriteUp: sampleRewriteWriteUp,
    undoRewrite: sampleUndoRewrite,
    tellAtlas: sampleTellAtlas,
    rateWriteUp: sampleRateWriteUp,
    askAboutPage: sampleAskAboutPage,
    suggestAsks: null,
    reportSuggestions: null,
    keptConversation: sampleKeptConversation,
  },
  account: {
    mailAccount: async () => null,
    settings: sampleSettings,
    setMorningBrief: sampleSetMorningBrief,
    devices: sampleDevices,
    timeZone: sampleTimeZone,
    atlasBalance: sampleAtlasBalance,
    atlasMailboxes: sampleAtlasMailboxes,
    signOut: sampleSignOut,
    signOutDevice: notYet,
    exportData: sampleExportData,
    forgetEverything: sampleForgetEverything,
    clearGlances: async () => 0,
  },
  files: {
    file: sampleFile,
    filePdf: sampleFilePdf,
    fileText: sampleFileText,
    fileSheets: sampleFileSheets,
    fileBytes: sampleFileBytes,
    canvas: async () => null,
    refreshCanvas: async () => ({ sources: [], refreshed_at: null }),
    canvasImage: async () => ({ media_type: null, data: null }),
    doc: async () => null,
    saveDoc: async () => ({ doc: null, refused: "Docs need Atlas." }),
    shares: async () => ({ shares: [], reachable: true }),
    share: async () => {
      throw new Error("Sharing needs Atlas.");
    },
    revokeShare: async () => undefined,
    fileDownload: async (id) => ({ bytes: await sampleFileBytes(id) }),
    saveFileToDrive: sampleSaveFileToDrive,
    macFiles: onThisMac,
    sessionFiles: async () => ({ files: [], homeProjects: new Set() }),
  },
  routines: {
    routines: sampleRoutines,
    setRoutineOn: sampleSetRoutineOn,
    deleteRoutine: sampleDeleteRoutine,
    restoreRoutine: sampleRestoreRoutine,
    runRoutine: sampleRunRoutine,
    readRoutine: sampleReadRoutine,
    saveRoutine: sampleSaveRoutine,
    routineSuggestions: sampleRoutineSuggestions,
    addSuggestion: sampleAddSuggestion,
    dismissSuggestion: sampleDismissSuggestion,
    restoreSuggestion: sampleRestoreSuggestion,
  },
  documents: {
    documents: sampleDocuments,
    document: sampleDocument,
    markDocumentRead: sampleMarkRead,
  },
  reminders: {
    reminders: sampleReminders,
    setReminder: sampleSetReminder,
    cancelReminder: sampleCancelReminder,
  },
};
