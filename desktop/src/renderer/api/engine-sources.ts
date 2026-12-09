// The window's page sources wired directly to EngineClient: no dev/sample build matrix in src/.
import type { EngineClient } from "../../shared/engine-client";
import { onTheWeb } from "../lib/platform";
import { withCardFiles } from "./card-file-sources";
import { chatSources } from "./chat-engine";
import { csvSources } from "./csv-upload";
import { accountSources, type AccountSources, engineRep } from "./engine-account";
import { engineConnectors } from "./engine-connectors";
import { engineDocuments } from "./engine-documents";
import { memorySources } from "./engine-memory";
import { engineRoutines, type RoutineSources } from "./engine-routines";
import { engineStarts } from "./engine-starts";
import { trailSources } from "./engine-trail";
import { vaultSources } from "./engine-vault";
import { engineTally } from "./engine-worth";
import { feedbackSources } from "./feedback";
import { linkedInSources } from "./linkedin-upload";
import { liveMeetingSources, type MeetingSources } from "./live-meetings";
import { onThisMac, throughAtlas, withMacFiles } from "./mac-file-sources";
import { publishedFileSources, type PublishedFileKeys } from "./published-files";
import { rolodexSources } from "./rolodex";
import { rolodexPageSources } from "./rolodex-pages";
import { withSentFiles } from "./sent-file-sources";
import type { AtlasSources } from "./sources";
import { teachingSources } from "./teaching";

const notYet = async (): Promise<never> => {
  throw new Error("Atlas can't change this here yet");
};

const EMPTY_REMINDERS: Pick<AtlasSources, "reminders" | "setReminder" | "cancelReminder"> = {
  reminders: async () => [],
  setReminder: notYet,
  cancelReminder: notYet,
};

type FileSources = Pick<AtlasSources, PublishedFileKeys | "filePicture" | "macFiles">;

interface EngineSourceOptions {
  proactivity?: boolean;
  briefs?: boolean;
  meetings?: MeetingSources;
  routines?: RoutineSources;
  documents?: Pick<AtlasSources, "documents" | "document" | "markDocumentRead">;
  account?: AccountSources;
  files?: FileSources;
  reminders?: Pick<AtlasSources, "reminders" | "setReminder" | "cancelReminder">;
}

/** Wire every page read and action directly to the running engine. */
export function engineSources(
  engine: EngineClient,
  options: EngineSourceOptions = {},
): AtlasSources {
  const connectors = engineConnectors({
    engine,
    openSignIn: (...page) => window.atlas.openSignIn(...page),
    signInRelay: () => window.atlas.signInRelay(),
  });
  const files =
    options.files ??
    withCardFiles(
      engine,
      withSentFiles(
        engine,
        withMacFiles(publishedFileSources(engine), onTheWeb() ? throughAtlas(engine) : onThisMac),
      ),
    );
  const briefs = options.briefs ?? !options.documents;
  return {
    ...chatSources(engine),
    ...teachingSources(engine),
    ...memorySources(engine),
    ...trailSources(engine),
    ...vaultSources(engine),
    ...feedbackSources(engine),
    ...rolodexSources(engine),
    ...rolodexPageSources(engine),
    ...csvSources(engine),
    ...linkedInSources(engine),
    ...connectors,
    ...(options.meetings ?? liveMeetingSources(engine)),
    ...engineTally(engine),
    ...engineRep(engine),
    ...(options.account ?? accountSources(engine)),
    ...files,
    ...(options.routines ?? engineRoutines(engine)),
    ...(options.documents ?? engineDocuments(engine)),
    ...engineStarts(engine),
    ...(options.reminders ?? EMPTY_REMINDERS),
    backs: { proactivity: options.proactivity ?? false, ...(briefs ? { briefs: true } : {}) },
  };
}
