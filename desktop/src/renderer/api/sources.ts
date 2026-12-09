// The data behind each page, one function per read or change, and the context pages read it
// through.
import type {
  AtlasBalance,
  AtlasMailbox,
  ModelProblemKind,
  RolodexChange,
  RolodexCreateResult,
  RolodexMergeResult,
  RolodexPage,
  RolodexPagesParams,
  RolodexPagesResult,
  StartersTodayResult,
  TeachingListResult,
  TeachingView,
} from "../../contract/generated";
import { createContext, use } from "react";
import type {
  CalendarCreateParams,
  CalendarOfferParams,
  CanvasImageResult,
  CanvasRefreshResult,
  CanvasView,
  DocSaveResult,
  DocView,
  ShareListResult,
  ShareView,
} from "../../contract/generated";
import type {
  AdminLink,
  ConnectorsRead,
  CsvRead,
  KeyAnswer,
  LinkedInRead,
  Refused,
  SignInCode,
  WaysIn,
  WhatItRead,
} from "./connectors";
import type { DocumentsList, OpenDocument } from "./documents";
import type {
  DrawnPicture,
  DrivePlace,
  Downloaded,
  FileWords,
  OpenFile,
  PdfRead,
  SheetsRead,
} from "./files";
import type { MacFiles } from "./mac-file-sources";
import type { SessionFiles } from "./session-files";
import type { ConnectedMailAccount } from "./mail";
import type { MeetingView } from "./meeting";
import type {
  AddableFile,
  Forgot,
  MemoryFile,
  MemoryFiles,
  MemoryMarkerItem,
  MemoryOverview,
  VoiceRefreshStatus,
} from "./memory";
import type { FreeBusyRead, MeetingsRead } from "./meetings";
import type { Tally } from "./worth";
import type { AnswerAboutPage, KeptConversation, SuggestAsks, SuggestionReports } from "./page-ask";
import type { PeopleRead } from "./people";
import type { PersonReminder, ReminderAsk } from "./person";
import type { CreateRolodexInput, MergeRolodexInput, PageRef } from "./rolodex-pages";
import type {
  RoutineReading,
  RoutinesRead,
  RoutineSuggestion,
  RoutineTemplate,
  SuggestionChanges,
  RoutineToSave,
  RunAnswer,
} from "./routines";
import type { ChatExtras, ChatSessionMark } from "./chat-extras";
import type { AccountTimeZone, BriefChanges, Device, Forgotten, SettingsRead } from "./settings";
import type { TrailPage } from "./trail";
import type { VaultSources } from "./engine-vault";
import type { FeedbackSources } from "./feedback";

/** The user as the main window shows them. */
export interface Rep {
  /** Their full name, as their sign-in has it; null when nothing names them. */
  name: string | null;
  /** Every address that is them (each connected account's), lowercase: a meeting's guests leave
   * these out. */
  addresses: readonly string[];
}

/** What this Atlas backs, so a control that could only fail isn't drawn. `proactivity`: documents
 * and reminders; `briefs`: retained morning/pre/post brief documents served by the engine. */
export interface Backs {
  proactivity: boolean;
  briefs?: boolean;
}

/** What broke when Atlas's AI model can't run: its message, recovery action, and reset time. */
export interface ModelHealthAlert {
  kind: "model";
  /** What broke: "Your free week's AI allowance is used up". */
  text: string;
  /** What it means or what to do. */
  detail: string;
  /** How many more need fixing besides it. */
  others: number;
  /** Recovery action offered on the banner: start a plan, open Settings › Models, or none. */
  action: "start_plan" | "open_model" | null;
  /** What class of model blocker stopped Atlas. */
  modelKind: ModelProblemKind | null;
  /** Unix seconds when a usage limit resets, when known (`modelKind === "plan_limit"`). */
  resetsAt: number | null;
}

/** What broke when a connected app's sign-in stopped: Reconnect opens its drawer. */
export interface ConnectionHealthAlert {
  kind: "connection";
  /** What broke: "Atlas lost access to your Google mail". */
  text: string;
  /** What it means or what to do. */
  detail: string;
  /** How many more need fixing besides it. */
  others: number;
  /** The connector whose sign-in stopped: Reconnect opens it. */
  connector: string | null;
  /** The app whose connection stopped, by its name ("Slack"). */
  app?: string;
  /** As whom that connection worked ("dana@northwind.io in Northwind"): said in the line's
   * title and description, not drawn. */
  account?: string | null;
}

/** What broke when a Self-hosted Atlas's own Chrome can't start. */
export interface BrowserHealthAlert {
  kind: "browser";
  /** What broke: "Atlas can't browse here: ...". */
  text: string;
  /** What it means or what to do. */
  detail: string;
  /** How many more need fixing besides it. */
  others: number;
  /** The command that fixes it, for the user to run on this computer: the line's key copies it. */
  command?: string;
}

/** The one thing most in need of fixing, in the user's words. */
export type HealthAlert = ModelHealthAlert | ConnectionHealthAlert | BrowserHealthAlert;

export interface AtlasSources extends VaultSources, FeedbackSources {
  demonstrations(sessionId?: string | null): Promise<TeachingListResult>;
  demonstration(id: string): Promise<TeachingView>;
  /** The new meeting's id; null when the invite waits on its card in Needs you instead (a spoken
   * invite the engine's floor holds: more than ten guests). */
  createMeeting?: (params: CalendarCreateParams) => Promise<string | null>;
  /** The user's and each guest's busy times between `from` and `to` (ms) on calendar `account` (the
   * selected one when absent). Absent where no engine serves it. */
  freeTime?: (
    attendees: readonly string[],
    from: number,
    to: number,
    account?: string,
  ) => Promise<FreeBusyRead>;
  /** Drafts the email offering two or three times as a card on Approvals, and has Atlas follow the
   * thread. Rejects with why, and then no card waits. Absent where no engine serves it. */
  offerTimes?: (offer: CalendarOfferParams) => Promise<void>;
  /** Drafts the email with the meeting's join link to `people` as a card on Approvals
   * (`calendar.send_link`). Rejects with why, and then no card waits. */
  sendLink?: (meetingId: string, people: readonly string[]) => Promise<void>;
  selectCalendar?: (connectionId: string) => Promise<void>;
  downloadTranscript?: (recordingId: string) => Promise<void>;
  retryRecording?: (recordingId: string) => Promise<void>;
  /** Tries the meeting's brief again after Atlas couldn't write it (`brief.generate`). */
  retryBrief?: (meetingId: string) => Promise<void>;
  /** Tries the meeting's write-up again after Atlas couldn't write it (`write_up.rewrite`). */
  retryWriteUp?: (recordingId: string) => Promise<void>;
  /** The page kinds Atlas answers about (`PageRef.kind`); absent, every page asks. */
  pageAsks?: readonly string[];
  rep(): Promise<Rep | null>;
  health(): Promise<HealthAlert | null>;
  documents(): Promise<DocumentsList>;
  /** One document for the reader; null when it isn't kept any more. */
  document(id: string): Promise<OpenDocument | null>;
  /** Stamps it read; resolves with when (ISO). */
  markDocumentRead(id: string): Promise<string>;
  /** The people a calendar's guests are (each an address or a name as it lists them), one record
   * each, as the pages that name people (the Calendar, a meeting) read them. */
  people(named: readonly string[]): Promise<PeopleRead>;
  /** A screen of the Rolodex's pages with their top blocks (one list's rows, those holding words,
   * or the people guests are), every list's count, how far the first fill has read, and who is
   * within reach. */
  rolodexPages(asked: RolodexPagesParams): Promise<RolodexPagesResult>;
  /** One page whole; null when none is at the path or holds the handle. */
  rolodexPage(ref: PageRef): Promise<RolodexPage | null>;
  /** A source note's markdown (its path starts `raw/`); null when there is none. */
  rolodexSource(path: string): Promise<string | null>;
  /** A page's History, newest first. */
  rolodexHistory(path: string, skip?: number): Promise<RolodexChange[]>;
  /** Undoes one change; rejects with the engine's words when a later change touched its files. */
  rolodexUndo(change: string): Promise<RolodexChange>;
  /** Creates a person or company page directly in the Rolodex. */
  rolodexCreate(asked: CreateRolodexInput): Promise<RolodexCreateResult>;
  /** Merges a duplicate Rolodex page into the kept page atomically. */
  rolodexMerge(asked: MergeRolodexInput): Promise<RolodexMergeResult>;
  reminders(email: string): Promise<PersonReminder[]>;
  /** `existed` when the same reminder was already set. */
  setReminder(ask: ReminderAsk): Promise<{ reminder: PersonReminder; existed: boolean }>;
  cancelReminder(id: string): Promise<void>;
  /** The user's meetings from `from` to `to` (ms); null when this Atlas can't read a calendar. */
  meetings(from: number, to: number): Promise<MeetingsRead | null>;
  /** One meeting with its recording; null when Atlas can't find it. */
  meeting(id: string): Promise<MeetingView | null>;
  /** Names a recorded meeting; the meeting the recording belongs to after, which is another one
   * when Rename took it off a calendar meeting Atlas had filed it under by its time, or null
   * where this Atlas can't say. */
  renameMeeting(recordId: string, name: string): Promise<string | null>;
  /** Every line from `from` says `to` from now on. */
  renameSpeaker(recordId: string, from: string, to: string): Promise<void>;
  /** Writes the write-up again from the transcript as it stands; Undo puts the earlier one back.
   * Fails as "unavailable" where this Atlas can't rewrite. */
  rewriteWriteUp(recordId: string): Promise<void>;
  undoRewrite(recordId: string): Promise<void>;
  /** Asks Atlas to do one of the user's commitments, with their answer to what it needs; "busy"
   * when Atlas has too much queued. Null where the engine doesn't file them. */
  tellAtlas:
    ((recordId: string, commitment: number, answer: string) => Promise<"filed" | "busy">) | null;
  /** The user's verdict on the write-up (null takes it back), and what was off. */
  rateWriteUp(recordId: string, verdict: "up" | "down" | null, note?: string): Promise<void>;
  /** This month's Grow and Save totals and answers; absent where nothing totals them. */
  tally?: () => Promise<Tally>;
  /** The month's money (`financial.summary`); with an area, only that work area's. */
  financial?: (
    area?: import("./financial").WorkArea,
  ) => Promise<import("../../contract/generated").FinancialSummary>;
  /** The rep's routines and the built-in ones, with this week's runs. */
  routines(): Promise<RoutinesRead>;
  /** What one run said, whole, as its row says it once open: a run whose listed words are only
   * their start (`Run.cut`); absent where every run's words come whole. */
  runWords?(routineId: string, taskId: string): Promise<string>;
  /** Draft or Off. */
  setRoutineOn(id: string, on: boolean): Promise<void>;
  /** Fixes a stuck routine: its answer to the question it asked, or its fix made (Try again);
   * it runs once. False when it was no longer stuck that way. */
  fixRoutine?(id: string, answer?: string): Promise<boolean>;
  stopRoutine?(id: string): Promise<void>;
  /** Deletes one of the user's own routines; `restoreRoutine` is its Undo. */
  deleteRoutine(id: string): Promise<void>;
  restoreRoutine(id: string): Promise<void>;
  /** Runs it once now, never beside a run already going; `dryRun` runs read-only without
   * side effects. */
  runRoutine(id: string, options?: { dryRun?: boolean }): Promise<RunAnswer>;
  /** Clears the routine's remembered progress and baseline snapshot. */
  resetRoutineMemory?(id: string): Promise<void>;
  /** A routine said in a sentence, as Atlas reads it; with `routineId`, as the change to that
   * saved routine (Edit), which Atlas reads against the instruction it keeps for it. */
  readRoutine(sentence: string, routineId?: string): Promise<RoutineReading>;
  /** Saves a routine of the user's own; null once Atlas has it, else what Atlas answered. */
  saveRoutine(routine: RoutineToSave): Promise<string | null>;
  /** The routines Atlas suggests; none from an Atlas that suggests none. */
  routineSuggestions(): Promise<RoutineSuggestion[]>;
  /** The routines to start from, with whether the apps each needs are connected. */
  routineTemplates?(): Promise<RoutineTemplate[]>;
  /** Makes a suggestion a routine of the user's own, as it was suggested or as they changed it
   * first; a refusal is a RoutineRefusal in Atlas's words. */
  addSuggestion(id: string, changed?: SuggestionChanges): Promise<void>;
  /** Atlas won't suggest it again for 30 days; `restoreSuggestion` is its Undo. */
  dismissSuggestion(id: string): Promise<void>;
  restoreSuggestion(id: string): Promise<void>;
  /** A work area's starts (`can.list`), with what is pinned and when each came and was used. */
  starts(
    area: import("./financial").WorkArea,
  ): Promise<import("../../contract/generated").CanListResult>;
  /** Pins a start on its area's page, or unpins it; the area's starts as they now read. A fifth
   * pin is refused. */
  pinStart(
    area: import("./financial").WorkArea,
    id: string,
    pinned: boolean,
  ): Promise<import("../../contract/generated").CanListResult>;
  /** What Atlas keeps in mind: About you, and what it remembers. */
  memoryOverview(): Promise<MemoryOverview>;
  /** Changes a memory wherever Atlas keeps it; a refusal rejects with a `MemoryRefusal`. */
  editMemory(id: string, text: string): Promise<void>;
  /** Removes a memory wherever Atlas keeps it; resolves with what puts it back. */
  removeMemory(id: string): Promise<string>;
  restoreMemory(undo: string): Promise<void>;
  /** Every memory file, line by line. */
  memoryFiles(): Promise<MemoryFiles>;
  /** Adds a line; "already" when the file has it. A refusal rejects with a `MemoryRefusal`. */
  addLine(file: AddableFile, text: string): Promise<"added" | "already">;
  /** Corrects a line in its file; resolves with what puts the old line back, where it can be (Your
   * voice). A refusal rejects with a `MemoryRefusal`. */
  fixLine(file: MemoryFile, from: string, to: string): Promise<string | null>;
  /** Removes a line from its file (Your voice's "Not me"); resolves with what puts it back, or
   * null when the line was already gone. */
  removeLine(file: MemoryFile, text: string): Promise<string | null>;
  /** Forgets a line's words everywhere Atlas keeps them, keeping a "don't relearn" marker; no
   * Undo. */
  forgetEverywhere(text: string): Promise<Forgot>;
  /** The "don't relearn" markers Forget kept. */
  memoryMarkers(): Promise<MemoryMarkerItem[]>;
  /** Removes a marker: Atlas may learn that topic again. */
  removeMarker(id: number): Promise<void>;
  restoreLine(file: MemoryFile, undo: string): Promise<void>;
  /** One of How you sell's answers; empty clears it. */
  saveSelling(key: string, value: string): Promise<void>;
  /** Keeps a line Atlas heard from someone else (by its key): it enters its file, still theirs.
   * A refusal rejects with a `MemoryRefusal`. */
  keepHeard(key: string): Promise<void>;
  /** Takes a line Atlas heard off Heard, not yet kept. */
  dismissHeard(key: string): Promise<void>;
  /** Refreshes Your voice on demand from sent mail and draft edits. */
  refreshVoice(): Promise<VoiceRefreshStatus>;
  /** The Trail, newest first; `before` reads the page that starts there; `words` narrows it to
   * the records they find. */
  trail(before: string | null, words?: string): Promise<TrailPage>;
  /** The user has seen these Trail records (by id): they stop being raised. */
  markTrailRead(ids: readonly string[]): Promise<void>;
  /** A file Atlas made; null when it isn't kept any more. */
  file(id: string): Promise<OpenFile | null>;
  deleteFile?: (id: string) => Promise<void>;
  /** The PDF a file's preview draws: the file, or the view-only PDF Atlas makes of an Office file
   * (a Drive file's pages as it is now). */
  filePdf(id: string): Promise<PdfRead>;
  /** A text or markdown file's words. */
  fileText(id: string): Promise<FileWords>;
  /** A spreadsheet's sheets as their cells show (a Drive file's as it is now); rejects for a file
   * it can't read. */
  fileSheets(id: string): Promise<SheetsRead>;
  /** The file itself, to show or play. */
  fileBytes(id: string): Promise<Uint8Array>;
  /** The Canvas a Canvas's file card names, at its newest version; null when it isn't kept. */
  canvas(fileId: string): Promise<CanvasView | null>;
  /** Reads the Canvas's connector sources with the user's connections (at most every 2 s; the
   * engine answers the kept values sooner) and answers every source's value. */
  refreshCanvas(fileId: string): Promise<CanvasRefreshResult>;
  /** One picture a Canvas holds, as base64; null fields when it holds none of that name. */
  canvasImage(canvasId: string, name: string): Promise<CanvasImageResult>;
  /** The Doc a Doc's file card names, at its newest version; null when it isn't kept. */
  doc(fileId: string): Promise<DocView | null>;
  /** Saves the user's edit as the Doc's next version, made from `version`; refused (with the
   * Doc as it is) when it changed since. */
  saveDoc(fileId: string, body: string, version: number): Promise<DocSaveResult>;
  /** A file's (or Canvas's, by any of its files) shares open now, the newest first, and whether
   * anyone else can reach Atlas to open one. */
  shares(fileId: string): Promise<ShareListResult>;
  /** Shares it with named people, or as a link that ends in `days`; rejects with why not. */
  share(fileId: string, how: { people: string[] } | { days: number }): Promise<ShareView>;
  /** Stops a share at once. */
  revokeShare(id: string): Promise<void>;
  /** The file as Download saves it: a Drive file as the Office file it is now, its name and how it
   * was read. */
  fileDownload(id: string): Promise<Downloaded>;
  /** The engine's copy of a picture the pane can't draw from its bytes (`OpenFile.preparedPicture`:
   * a JPEG, or a PNG with transparency); absent where no file is drawn so. */
  filePicture?: (id: string) => Promise<DrawnPicture>;
  /**
   * Places the file in the user's Drive or OneDrive; rejects with a `DriveRefusal` as its message.
   */
  saveFileToDrive(id: string): Promise<DrivePlace>;
  /** The mailbox Atlas is signed in to; null before the user connects one. */
  mailAccount(): Promise<ConnectedMailAccount | null>;
  /** Every tool Atlas can connect, by kind, and where each stands. */
  connectors(): Promise<ConnectorsRead>;
  /** Opens a connector's sign-in in the user's browser and resolves once the connection lands, with
   * the account it reads as; `signal` gives up waiting. `answers`: what its drawer asks first, by
   * id; `as`: the email to sign in as. Where the sign-in is a code to type on the provider's page,
   * `shown` is handed the code before the wait, and without `shown` it rejects. */
  signInTo(
    id: string,
    signal: AbortSignal,
    answers?: Record<string, string>,
    as?: string,
    shown?: (code: SignInCode) => void,
  ): Promise<string | null>;
  /** Connects one with the key the user pasted (`values.key`, beside what else its drawer asks),
   * once Atlas has checked it: the connection, or the connector's own words for why not. */
  connectWithKey(id: string, values: Record<string, string>): Promise<KeyAnswer>;
  /** A link the user sends their admin to sign in to a connector only an admin may connect. */
  inviteAdmin(id: string): Promise<AdminLink>;
  /** Keeps the client ID and secret of the user's own app with a connector's provider, which its
   * sign-in then goes through; rejects with Atlas's words for why not. */
  saveOwnApp(id: string, clientId: string, clientSecret: string): Promise<void>;
  /** Forgets the user's own app with a connector's provider, while nothing is connected. */
  removeOwnApp(id: string): Promise<void>;
  /** Connects the account whose token the user's own app with a connector's provider showed,
   * once Atlas has checked it: the account it reads as; rejects with Atlas's words for why not. */
  connectOwnApp(id: string, token: string): Promise<string | null>;
  /** Keeps the user's answers to what a connection asks, by question id. */
  saveAnswers(id: string, answers: Record<string, string>): Promise<void>;
  /** Points the user's mail at another account and resolves with it once the switch lands, then
   * lets the old account go, with `delete` what Atlas read from it; nothing changes until it
   * does. */
  switchAccount(id: string, signal: AbortSignal, read: WhatItRead): Promise<string | null>;
  /** Stops reading a connector and deletes its sign-in or key, and with `delete` what Atlas read
   * from the account. */
  disconnect(id: string, read: WhatItRead): Promise<void>;
  /** Reads a CSV export from any CRM into the Rolodex: what landed, or why Atlas won't read it. */
  addFromCsv(file: File): Promise<CsvRead | Refused>;
  /** Reads the user's LinkedIn connections file (LinkedIn's zip, or the CSV inside it). */
  addLinkedInConnections(file: File): Promise<LinkedInRead | Refused>;
  /** The files Atlas takes directly, and the LinkedIn file it last read. */
  waysIn(): Promise<WaysIn>;
  /** The user's settings; null where this Atlas keeps none. */
  settings(): Promise<SettingsRead | null>;
  setMorningBrief(on: boolean): Promise<void>;
  setMorningTime?(time: string): Promise<void>;
  /** Sets when the meeting briefs come and which meetings get them. */
  configureBriefs?(changes: BriefChanges): Promise<void>;
  /** The user's name, as every page says it. */
  renameRep(name: string): Promise<void>;
  /** The computers and phones signed in to the user's Atlas. */
  devices(): Promise<Device[]>;
  /** The user's time zone and the computer it came from; null until a computer says its zone. */
  timeZone(): Promise<AccountTimeZone | null>;
  /** The user's Atlas balance and its entries; null where this Atlas keeps none. */
  atlasBalance(): Promise<AtlasBalance | null>;
  /** The user's Atlas mailboxes, the soonest to end first; null where this Atlas keeps none. */
  atlasMailboxes(): Promise<AtlasMailbox[] | null>;
  /** Signs this computer out of Atlas; the user's other computers stay signed in. */
  signOut(): Promise<void>;
  /** Where the window reads a file on the user's Mac: this Mac, or at the website the Mac that has
   * it, through the engine. */
  macFiles: MacFiles;
  /** Signs one of the Account's other Devices out, and forgets the computer it is; rejects when
   * nothing changed. */
  signOutDevice(device: Device): Promise<void>;
  /** Every session and the user's memory, as one JSON file. */
  exportData(): Promise<Uint8Array>;
  /** Deletes every session and the user's memory, now. */
  forgetEverything(): Promise<Forgotten>;
  /** Deletes stored Glances history and empties this computer's Glances outbox. */
  clearGlances(): Promise<number>;
  /** Which of the chat pieces the engine backs one by one this Atlas backs. */
  chatExtras(): Promise<ChatExtras>;
  /** The files published for a session, newest first, and the old Projects' moved folders. */
  sessionFiles(sessionId: string): Promise<SessionFiles>;
  /** The sessions Atlas works in, or that wait on the user, by id. */
  sessionMarks(): Promise<Record<string, ChatSessionMark>>;
  /** What an empty new chat offers from the user's day and to try, as Atlas wrote them ahead
   * (`starters.today`). */
  starters(): Promise<StartersTodayResult>;
  /** Atlas's answer about the page, given what was asked on it before; null where nothing answers
   * about a page yet, which hides every page's ask. */
  askAboutPage: AnswerAboutPage | null;
  /** What Atlas suggests asking on a page; null where Atlas suggests nothing, so no page shows a
   * suggestion. */
  suggestAsks: SuggestAsks | null;
  /** Where what the user was shown and picked of those suggestions is reported; null where
   * nothing records it. */
  reportSuggestions: SuggestionReports | null;
  /** What this Atlas backs beyond its reads; a control for what it doesn't is not shown. */
  backs: Backs;
  /** What was asked in a page's kept conversation (a meeting's Chat tab) before. */
  keptConversation: KeptConversation;
}

export const SourcesContext = createContext<AtlasSources | null>(null);

export function useSources(): AtlasSources {
  const sources = use(SourcesContext);
  if (!sources) throw new Error("useSources needs the main window's SourcesContext");
  return sources;
}
