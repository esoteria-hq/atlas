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
  sampleRoutineTemplates,
  sampleRunRoutine,
  sampleSaveRoutine,
  sampleSetRoutineOn,
} from "./sample-routines";
import {
  sampleDevices,
  sampleTimeZone,
  sampleExportData,
  sampleForgetEverything,
  sampleSetMorningBrief,
  sampleSetMorningTime,
  sampleSettings,
  sampleSignOut,
} from "./sample-settings";
import { notYet } from "./empty";
import type { ChatApi } from "../../src/renderer/api/chat-engine";
import type { DocumentsApi } from "../../src/renderer/api/documents";
import type { AccountSources } from "../../src/renderer/api/engine-account";
import type { FilesApi } from "../../src/renderer/api/files";
import { onThisMac } from "../../src/renderer/api/mac-file-sources";
import type { MeetingsApi } from "../../src/renderer/api/meetings";
import type { RemindersApi } from "../../src/renderer/api/person";
import type { RoutinesApi } from "../../src/renderer/api/routines";

export const SAMPLES: {
  meetings: MeetingsApi;
  pageAsks: Pick<
    ChatApi,
    "askAboutPage" | "suggestAsks" | "reportSuggestions" | "keptConversation"
  >;
  account: AccountSources;
  files: FilesApi;
  routines: RoutinesApi;
  documents: DocumentsApi;
  reminders: RemindersApi;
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
  },
  pageAsks: {
    askAboutPage: sampleAskAboutPage,
    suggestAsks: null,
    reportSuggestions: null,
    keptConversation: sampleKeptConversation,
  },
  account: {
    settings: sampleSettings,
    setMorningBrief: sampleSetMorningBrief,
    setMorningTime: sampleSetMorningTime,
    devices: sampleDevices,
    timeZone: sampleTimeZone,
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
    canvasVersions: async () => ({ canvas_id: null, versions: [] }),
    canvasDiff: async () => ({ diff: null }),
    refreshCanvas: async () => ({ sources: [], refreshed_at: null }),
    allowCanvasLive: async () => ({ sources: [], refreshed_at: null }),
    setCanvasFeedback: async (_fileId, rating) => ({ feedback: rating }),
    canvasImage: async () => ({ media_type: null, data: null }),
    doc: async () => null,
    docVersions: async () => ({ doc_id: null, versions: [] }),
    docDiff: async () => ({ diff: null }),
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
    routineTemplates: sampleRoutineTemplates,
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
