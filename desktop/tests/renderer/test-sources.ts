// Test and preview source overrides routed onto the domain-scoped EngineApi modules.
import { backsApi, type Backs } from "../../src/renderer/api/backs";
import { chatApi, type ChatApi } from "../../src/renderer/api/chat-engine";
import type { ConnectorsApi } from "../../src/renderer/api/connectors";
import type { DocumentsApi } from "../../src/renderer/api/documents";
import { accountApi } from "../../src/renderer/api/engine-account";
import type { EngineApi } from "../../src/renderer/api/engine-api";
import { connectorsApi } from "../../src/renderer/api/engine-connectors";
import { documentsApi } from "../../src/renderer/api/engine-documents";
import { memoryApi } from "../../src/renderer/api/engine-memory";
import { referencesApi } from "../../src/renderer/api/engine-references";
import { routinesApi } from "../../src/renderer/api/engine-routines";
import { startsApi, type StartsApi } from "../../src/renderer/api/engine-starts";
import { trailApi } from "../../src/renderer/api/engine-trail";
import { vaultApi, type VaultSources } from "../../src/renderer/api/engine-vault";
import { worthApi } from "../../src/renderer/api/engine-worth";
import { feedbackApi, type FeedbackSources } from "../../src/renderer/api/feedback";
import type { FilesApi } from "../../src/renderer/api/files";
import { meetingsApi, recordingActionsApi } from "../../src/renderer/api/live-meetings";
import type { MeetingsApi, RecordingActionsApi } from "../../src/renderer/api/meetings";
import type { MemoryApi } from "../../src/renderer/api/memory";
import type { ReferencesApi } from "../../src/renderer/api/references";
import { remindersApi, type RemindersApi } from "../../src/renderer/api/person";
import { filesApi } from "../../src/renderer/api/published-files";
import { rolodexApi, type RolodexApi } from "../../src/renderer/api/rolodex-pages";
import type { RoutinesApi } from "../../src/renderer/api/routines";
import type { AccountApi } from "../../src/renderer/api/settings";
import { teachingApi, type TeachingApi } from "../../src/renderer/api/teaching";
import type { TrailApi } from "../../src/renderer/api/trail";
import type { WorthApi } from "../../src/renderer/api/worth";
import type { EngineClient } from "../../src/shared/engine-client";

export type TestSources = TeachingApi &
  VaultSources &
  FeedbackSources &
  StartsApi &
  TrailApi &
  WorthApi &
  DocumentsApi &
  RemindersApi &
  RolodexApi &
  ChatApi &
  MemoryApi &
  ReferencesApi &
  ConnectorsApi &
  AccountApi &
  FilesApi &
  RoutinesApi &
  MeetingsApi &
  RecordingActionsApi & { backs: Backs };

export type TestSourcePatch = { [K in keyof TestSources]?: TestSources[K] | undefined };

type AnyDomainApi = {
  override(engine: EngineClient, patch: Record<string, unknown>): void;
  replace(engine: EngineClient, value: Record<string, unknown>): void;
};

const asAny = <T extends object>(api: EngineApi<T>): AnyDomainApi => api as unknown as AnyDomainApi;

const TEACHING = asAny(teachingApi);
const VAULT = asAny(vaultApi);
const FEEDBACK = asAny(feedbackApi);
const STARTS = asAny(startsApi);
const TRAIL = asAny(trailApi);
const WORTH = asAny(worthApi);
const DOCUMENTS = asAny(documentsApi);
const REMINDERS = asAny(remindersApi);
const ROLODEX = asAny(rolodexApi);
const CHAT = asAny(chatApi);
const MEMORY = asAny(memoryApi);
const REFERENCES = asAny(referencesApi);
const CONNECTORS = asAny(connectorsApi);
const ACCOUNT = asAny(accountApi);
const FILES = asAny(filesApi);
const ROUTINES = asAny(routinesApi);
const MEETINGS = asAny(meetingsApi);
const RECORDING_ACTIONS = asAny(recordingActionsApi);

const API_FOR_KEY: Record<Exclude<keyof TestSources, "backs">, AnyDomainApi> = {
  // teachingApi
  demonstrations: TEACHING,
  demonstration: TEACHING,
  // vaultApi
  vaultEntries: VAULT,
  saveVaultEntry: VAULT,
  editVaultEntry: VAULT,
  saveVaultLogin: VAULT,
  editVaultLogin: VAULT,
  removeVaultEntry: VAULT,
  // feedbackApi
  tellUs: FEEDBACK,
  // startsApi
  starts: STARTS,
  pinStart: STARTS,
  // trailApi
  trail: TRAIL,
  markTrailRead: TRAIL,
  // worthApi
  tally: WORTH,
  financial: WORTH,
  // documentsApi
  documents: DOCUMENTS,
  document: DOCUMENTS,
  markDocumentRead: DOCUMENTS,
  // remindersApi
  reminders: REMINDERS,
  setReminder: REMINDERS,
  cancelReminder: REMINDERS,
  // rolodexApi
  people: ROLODEX,
  rolodexPages: ROLODEX,
  rolodexPage: ROLODEX,
  rolodexSource: ROLODEX,
  rolodexHistory: ROLODEX,
  rolodexUndo: ROLODEX,
  rolodexCreate: ROLODEX,
  rolodexMerge: ROLODEX,
  // chatApi
  chatExtras: CHAT,
  sessionMarks: CHAT,
  starters: CHAT,
  askAboutPage: CHAT,
  suggestAsks: CHAT,
  reportSuggestions: CHAT,
  keptConversation: CHAT,
  pageAsks: CHAT,
  // memoryApi
  memoryOverview: MEMORY,
  editMemory: MEMORY,
  removeMemory: MEMORY,
  restoreMemory: MEMORY,
  memoryFiles: MEMORY,
  addLine: MEMORY,
  fixLine: MEMORY,
  removeLine: MEMORY,
  forgetEverywhere: MEMORY,
  memoryMarkers: MEMORY,
  removeMarker: MEMORY,
  restoreLine: MEMORY,
  saveSelling: MEMORY,
  keepHeard: MEMORY,
  dismissHeard: MEMORY,
  refreshVoice: MEMORY,
  importPreview: MEMORY,
  importCommit: MEMORY,
  // referencesApi
  referencesList: REFERENCES,
  addReference: REFERENCES,
  removeReference: REFERENCES,
  readReference: REFERENCES,
  // connectorsApi
  health: CONNECTORS,
  mailAccount: CONNECTORS,
  connectors: CONNECTORS,
  signInTo: CONNECTORS,
  connectWithKey: CONNECTORS,
  inviteAdmin: CONNECTORS,
  saveOwnApp: CONNECTORS,
  removeOwnApp: CONNECTORS,
  connectOwnApp: CONNECTORS,
  saveAnswers: CONNECTORS,
  switchAccount: CONNECTORS,
  disconnect: CONNECTORS,
  waysIn: CONNECTORS,
  addFromCsv: CONNECTORS,
  addLinkedInConnections: CONNECTORS,
  // accountApi
  rep: ACCOUNT, // allow-word: rep
  settings: ACCOUNT,
  setMorningBrief: ACCOUNT,
  setMorningTime: ACCOUNT,
  configureBriefs: ACCOUNT,
  renameRep: ACCOUNT,
  devices: ACCOUNT,
  timeZone: ACCOUNT,
  signOut: ACCOUNT,
  signOutDevice: ACCOUNT,
  exportData: ACCOUNT,
  forgetEverything: ACCOUNT,
  clearGlances: ACCOUNT,
  // filesApi
  file: FILES,
  deleteFile: FILES,
  filePdf: FILES,
  fileText: FILES,
  fileSheets: FILES,
  fileBytes: FILES,
  canvas: FILES,
  canvasVersions: FILES,
  canvasDiff: FILES,
  refreshCanvas: FILES,
  allowCanvasLive: FILES,
  setCanvasFeedback: FILES,
  canvasImage: FILES,
  doc: FILES,
  docVersions: FILES,
  docDiff: FILES,
  saveDoc: FILES,
  shares: FILES,
  share: FILES,
  revokeShare: FILES,
  fileDownload: FILES,
  filePicture: FILES,
  saveFileToDrive: FILES,
  sessionFiles: FILES,
  macFiles: FILES,
  // routinesApi
  routines: ROUTINES,
  runWords: ROUTINES,
  routineRuns: ROUTINES,
  setRoutineOn: ROUTINES,
  setRoutineMuted: ROUTINES,
  fixRoutine: ROUTINES,
  stopRoutine: ROUTINES,
  deleteRoutine: ROUTINES,
  restoreRoutine: ROUTINES,
  runRoutine: ROUTINES,
  resetRoutineMemory: ROUTINES,
  readRoutine: ROUTINES,
  saveRoutine: ROUTINES,
  routineSuggestions: ROUTINES,
  routineTemplates: ROUTINES,
  addSuggestion: ROUTINES,
  dismissSuggestion: ROUTINES,
  restoreSuggestion: ROUTINES,
  // meetingsApi
  meetings: MEETINGS,
  meeting: MEETINGS,
  renameMeeting: MEETINGS,
  renameSpeaker: MEETINGS,
  rewriteWriteUp: MEETINGS,
  undoRewrite: MEETINGS,
  tellAtlas: MEETINGS,
  rateWriteUp: MEETINGS,
  createMeeting: MEETINGS,
  freeTime: MEETINGS,
  offerTimes: MEETINGS,
  sendLink: MEETINGS,
  selectCalendar: MEETINGS,
  recordingVisual: MEETINGS,
  // recordingActionsApi
  downloadTranscript: RECORDING_ACTIONS,
  retryRecording: RECORDING_ACTIONS,
  retryBrief: RECORDING_ACTIONS,
  retryWriteUp: RECORDING_ACTIONS,
};

/** Routes every own key in `patch` (including explicit `undefined`) onto its domain EngineApi. */
export function applyTestSources(engine: EngineClient, patch: TestSourcePatch): void {
  const byApi = new Map<AnyDomainApi, Record<string, unknown>>();
  for (const key of Object.keys(patch) as (keyof TestSources)[]) {
    if (!Object.hasOwn(patch, key)) continue;
    if (key === "backs") {
      if (patch.backs !== undefined) backsApi.replace(engine, patch.backs);
      continue;
    }
    const api = API_FOR_KEY[key];
    if (!api) continue;
    let group = byApi.get(api);
    if (!group) {
      group = {};
      byApi.set(api, group);
    }
    group[key] = patch[key];
  }
  for (const [api, group] of byApi) api.override(engine, group);
}

/** Replaces every domain API on `engine` with null stubs, for isolated component tests. */
export function installNullSources(engine: EngineClient): void {
  const byApi = new Map<AnyDomainApi, Record<string, unknown>>();
  const stub = async () => null;
  for (const [key, api] of Object.entries(API_FOR_KEY)) {
    let group = byApi.get(api);
    if (!group) {
      group = {};
      byApi.set(api, group);
    }
    group[key] = stub;
  }
  for (const [api, group] of byApi) api.replace(engine, group);
  backsApi.replace(engine, { proactivity: false });
}
