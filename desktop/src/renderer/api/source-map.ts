// Who serves each of the window's reads, in each build: the one place that decides. The reads fall
// into groups, each the reads one backend serves together; a group has the servers it has (the
// engine's, the samples' in `sample.ts`, nothing in `empty.ts`), and `SERVED` says which one
// serves it in a packaged build, under `bun run dev` and in the tests' window. `sourcesFor`
// assembles the window's sources from it; a test or the preview chooses other servers for some
// groups (`served`) and gives its own members over what it assembles.
import type { EngineClient } from "../../shared/engine-client";
import { onTheWeb } from "../lib/platform";
import { withCardFiles } from "./card-file-sources";
import { chatSources } from "./chat-engine";
import { csvSources, type CsvUpload } from "./csv-upload";
import { EMPTY } from "./empty";
import { accountSources, engineRep } from "./engine-account";
import { engineConnectors, type EngineServed } from "./engine-connectors";
import { engineDocuments } from "./engine-documents";
import { engineStarts } from "./engine-starts";
import { memorySources, type MemoryFromEngine } from "./engine-memory";
import { engineRoutines } from "./engine-routines";
import { trailSources, type TrailFromEngine } from "./engine-trail";
import { vaultSources, type VaultFromEngine } from "./engine-vault";
import { engineTally } from "./engine-worth";
import { feedbackSources, type FeedbackFromEngine } from "./feedback";
import { linkedInSources, type LinkedInUpload } from "./linkedin-upload";
import { liveMeetingSources } from "./live-meetings";
import { onThisMac, throughAtlas, withMacFiles } from "./mac-file-sources";
import { publishedFileSources } from "./published-files";
import { rolodexSources } from "./rolodex";
import { rolodexPageSources, type RolodexPages } from "./rolodex-pages";
import { SAMPLES } from "./sample";
import { withSentFiles } from "./sent-file-sources";
import type { AtlasSources } from "./sources";
import { teachingSources, type TeachingFromEngine } from "./teaching";

/** Each group's reads (every member of `AtlasSources` but `backs` is in exactly one). */
export interface GroupReads {
  chat: "chatExtras" | "sessionMarks" | "starters";
  teaching: TeachingFromEngine;
  memory: MemoryFromEngine;
  trail: TrailFromEngine;
  vault: VaultFromEngine;
  /** The notes the user sends Esoteria with Tell us. */
  feedback: FeedbackFromEngine;
  /** The people other pages name, the Rolodex's pages, and a CSV or LinkedIn's file dropped on
   * Connectors. */
  rolodex: "people" | RolodexPages | CsvUpload | LinkedInUpload;
  /** The connectors with the user's connections under each, and the health line. */
  connectors: EngineServed;
  /** The calendar, a meeting's recording and write-up, and the asks on a page. */
  meetings:
    | "meetings"
    | "freeTime"
    | "selectCalendar"
    | "createMeeting"
    | "offerTimes"
    | "sendLink"
    | "meeting"
    | "renameMeeting"
    | "renameSpeaker"
    | "downloadTranscript"
    | "tellAtlas"
    | "rateWriteUp"
    | "rewriteWriteUp"
    | "undoRewrite"
    | "retryRecording"
    | "retryBrief"
    | "retryWriteUp"
    | "pageAsks"
    | "askAboutPage"
    | "keptConversation"
    | "suggestAsks"
    | "reportSuggestions";
  /** Home's month line and What Atlas did's doors. */
  tally: "tally" | "financial";
  rep: "rep" | "renameRep"; // allow-word: rep
  /** The user's settings, devices, time zone, balance, mailboxes, mail sign-in,
   * signing out, and Privacy's export and forget. */
  account:
    | "devices"
    | "timeZone"
    | "atlasBalance"
    | "atlasMailboxes"
    | "mailAccount"
    | "signOut"
    | "signOutDevice"
    | "settings"
    | "setMorningBrief"
    | "setMorningTime"
    | "configureBriefs"
    | "exportData"
    | "forgetEverything";
  /** A file Atlas made, a Canvas, a Doc and their shares, a session's files, and where a file on
   * the user's Mac is read. */
  files:
    | "file"
    | "fileBytes"
    | "fileDownload"
    | "filePdf"
    | "fileText"
    | "fileSheets"
    | "filePicture"
    | "deleteFile"
    | "canvas"
    | "refreshCanvas"
    | "canvasImage"
    | "doc"
    | "saveDoc"
    | "shares"
    | "share"
    | "revokeShare"
    | "saveFileToDrive"
    | "sessionFiles"
    | "macFiles";
  routines:
    | "routines"
    | "runWords"
    | "setRoutineOn"
    | "fixRoutine"
    | "stopRoutine"
    | "deleteRoutine"
    | "restoreRoutine"
    | "runRoutine"
    | "readRoutine"
    | "saveRoutine"
    | "routineSuggestions"
    | "routineTemplates"
    | "upcomingRuns"
    | "addSuggestion"
    | "dismissSuggestion"
    | "restoreSuggestion";
  /** What Atlas wrote: briefs, reports and the documents from the user's chats. */
  documents: "documents" | "document" | "markDocumentRead";
  /** Each work area's starts and the user's pins. */
  starts: "starts" | "pinStart";
  /** The reminders the user sets on a person. */
  reminders: "reminders" | "setReminder" | "cancelReminder";
}

export type Group = keyof GroupReads;

type Ungrouped = Exclude<keyof AtlasSources, GroupReads[Group] | "backs">;
type InTwo = { [G in Group]: GroupReads[G] & GroupReads[Exclude<Group, G>] }[Group];
type None<T extends never> = T;
/** Holds when every member but `backs` is in a group, and in one only: a member left out or put
 * in two fails type checking here, naming it. */
export type EveryMemberInOneGroup = None<Ungrouped | InTwo>;

/** One group's members, as its servers give them. */
export type Reads<G extends Group> = Pick<AtlasSources, GroupReads[G]>;

/** What a server is built from: the window's engine, and its connectors (whose sign-in
 * the account's mail sign-in uses). */
export interface Wiring {
  engine: EngineClient;
  connectors: Reads<"connectors">;
}

type Server = "engine" | "sample" | "empty";

/** The files as the engine keeps them, an id on the user's Mac read from this Mac (at the website,
 * from the Mac that has it through the engine), a file the user sent and a card's file read back
 * from the engine. */
const engineFiles = ({ engine }: Wiring): Reads<"files"> =>
  withCardFiles(
    engine,
    withSentFiles(
      engine,
      withMacFiles(publishedFileSources(engine), onTheWeb() ? throughAtlas(engine) : onThisMac),
    ),
  );

/** Each group's servers (a test reads them, to check each gives its own group's members only). */
export const GROUPS = {
  chat: { engine: ({ engine }) => chatSources(engine) },
  teaching: { engine: ({ engine }) => teachingSources(engine) },
  memory: { engine: ({ engine }) => memorySources(engine) },
  trail: { engine: ({ engine }) => trailSources(engine) },
  vault: { engine: ({ engine }) => vaultSources(engine) },
  feedback: { engine: ({ engine }) => feedbackSources(engine) },
  rolodex: {
    engine: ({ engine }) => ({
      ...rolodexSources(engine),
      ...rolodexPageSources(engine),
      ...csvSources(engine),
      ...linkedInSources(engine),
    }),
  },
  connectors: { engine: ({ connectors }) => connectors },
  meetings: {
    engine: ({ engine }) => liveMeetingSources(engine),
    sample: () => SAMPLES.meetings,
    empty: () => EMPTY.meetings,
  },
  tally: { engine: ({ engine }) => engineTally(engine) },
  rep: { engine: ({ engine }) => engineRep(engine) }, // allow-word: rep
  account: {
    engine: ({ engine }) => accountSources(engine),
    sample: () => SAMPLES.account,
  },
  files: { engine: engineFiles, sample: () => SAMPLES.files },
  routines: {
    engine: ({ engine }) => engineRoutines(engine),
    sample: () => SAMPLES.routines,
    empty: () => EMPTY.routines,
  },
  documents: {
    engine: ({ engine }) => engineDocuments(engine),
    sample: () => SAMPLES.documents,
    empty: () => EMPTY.documents,
  },
  reminders: { sample: () => SAMPLES.reminders, empty: () => EMPTY.reminders },
  starts: { engine: ({ engine }) => engineStarts(engine) },
} satisfies { [G in Group]: Partial<Record<Server, (wiring: Wiring) => Reads<G>>> };

/** The servers a group has. */
export type ServerOf<G extends Group> = keyof (typeof GROUPS)[G] & Server;

export type Build = "packaged" | "dev" | "tests";

/** Some groups' servers, chosen over a build's. */
export type Served = { [G in Group]?: ServerOf<G> };

/** Who serves each group in each build. A packaged build reads the engine, or nothing where no
 * backend exists yet, so a user never sees invented people; `bun run dev` reads the samples where
 * the engine serves nothing a page could be worked on with; the tests' window reads the engine
 * (the fake engine), with the meetings empty unless a test asks for them. */
export const SERVED: { [G in Group]: Record<Build, ServerOf<G>> } = {
  chat: { packaged: "engine", dev: "engine", tests: "engine" },
  teaching: { packaged: "engine", dev: "engine", tests: "engine" },
  memory: { packaged: "engine", dev: "engine", tests: "engine" },
  trail: { packaged: "engine", dev: "engine", tests: "engine" },
  vault: { packaged: "engine", dev: "engine", tests: "engine" },
  feedback: { packaged: "engine", dev: "engine", tests: "engine" },
  rolodex: { packaged: "engine", dev: "engine", tests: "engine" },
  connectors: { packaged: "engine", dev: "engine", tests: "engine" },
  meetings: { packaged: "engine", dev: "engine", tests: "empty" },
  // A sample total or a sample name beside real cards misleads, so these are the engine's in
  // every build.
  tally: { packaged: "engine", dev: "engine", tests: "engine" },
  rep: { packaged: "engine", dev: "engine", tests: "engine" }, // allow-word: rep
  account: { packaged: "engine", dev: "sample", tests: "engine" },
  files: { packaged: "engine", dev: "sample", tests: "engine" },
  routines: { packaged: "engine", dev: "engine", tests: "engine" },
  documents: { packaged: "engine", dev: "engine", tests: "engine" },
  reminders: { packaged: "empty", dev: "sample", tests: "empty" },
  starts: { packaged: "engine", dev: "engine", tests: "engine" },
};

/** Whether the build backs proactivity's Documents and Remind me (`Backs.proactivity`): the
 * samples show what Atlas will do, and a test's Atlas backs every control unless it says
 * otherwise. */
const PROACTIVITY: Record<Build, boolean> = { packaged: false, dev: true, tests: true };

/** The window's sources in `build`, with `served` choosing other servers for some groups. */
export function sourcesFor({
  engine,
  build,
  served = {},
}: {
  engine: EngineClient;
  build: Build;
  served?: Served;
}): AtlasSources {
  const by = <G extends Group>(group: G): ServerOf<G> => served[group] ?? SERVED[group][build];
  const wiring: Wiring = {
    engine,
    connectors: engineConnectors({
      engine,
      openSignIn: (...page) => window.atlas.openSignIn(...page),
      signInRelay: () => window.atlas.signInRelay(),
    }),
  };
  return {
    ...GROUPS.chat[by("chat")](wiring),
    ...GROUPS.teaching[by("teaching")](wiring),
    ...GROUPS.memory[by("memory")](wiring),
    ...GROUPS.trail[by("trail")](wiring),
    ...GROUPS.vault[by("vault")](wiring),
    ...GROUPS.feedback[by("feedback")](wiring),
    ...GROUPS.rolodex[by("rolodex")](wiring),
    ...GROUPS.connectors[by("connectors")](wiring),
    ...GROUPS.meetings[by("meetings")](wiring),
    ...GROUPS.tally[by("tally")](wiring),
    ...GROUPS.rep[by("rep")](wiring), // allow-word: rep
    ...GROUPS.account[by("account")](wiring),
    ...GROUPS.files[by("files")](wiring),
    ...GROUPS.routines[by("routines")](wiring),
    ...GROUPS.documents[by("documents")](wiring),
    ...GROUPS.starts[by("starts")](wiring),
    // Neither of the reminders' servers needs the engine.
    ...GROUPS.reminders[by("reminders")](),
    // Briefs come with the engine's documents, which the page reads again while it is open.
    backs: {
      proactivity: PROACTIVITY[build],
      ...(by("documents") === "engine" ? { briefs: true } : {}),
    },
  };
}
