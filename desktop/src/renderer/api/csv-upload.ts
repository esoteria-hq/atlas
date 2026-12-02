// A CSV export the rep drops on the Connectors page, asked of the engine (rolodex.upload_csv): the
// file's text goes whole, with its name, and what landed comes back; a file the engine won't read
// comes back as its words. LinkedIn's connections file goes its own way (linkedin-upload.ts), which
// also says which files this Atlas takes. The engine sends rolodex.changed after.
import { answerOf } from "../../shared/engine-client";
import { RPC_ERROR_CODES } from "../../contract/generated";
import type { CsvRead, Refused } from "./connectors";
import { type EngineClient, EngineError } from "../../shared/engine-client";
import type { AtlasSources } from "./sources";

/** The files the engine takes. */
export type CsvUpload = "addFromCsv";

export function csvSources(engine: EngineClient): Pick<AtlasSources, CsvUpload> {
  return {
    addFromCsv: async (file): Promise<CsvRead | Refused> => {
      try {
        return await engine
          .once("rolodex.upload_csv", {
            name: file.name,
            text: await file.text(),
          })
          .then(answerOf);
      } catch (error) {
        return refusedOr(error);
      }
    },
  };
}

/** The engine's refusal of a file, in its words; anything else thrown again. */
export function refusedOr(error: unknown): Refused {
  if (error instanceof EngineError && error.code === RPC_ERROR_CODES.INVALID_PARAMS)
    return { refused: error.message };
  throw error;
}
