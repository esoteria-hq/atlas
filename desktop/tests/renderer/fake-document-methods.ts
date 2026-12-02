// The fake engine's Documents methods, as the engine answers them: the list with each one's
// preview and the user's own today, a document, and marking one read. The documents stay on the
// engine (`documents`).
import { dayKeyOf } from "../../src/renderer/lib/time";
import type { FakeEngine } from "./fake-engine";

type DocumentMethod = "document.get" | "document.list" | "document.read";

/** These methods over `engine.documents`. */
export function documentHandlers(engine: FakeEngine): Pick<FakeEngine["handlers"], DocumentMethod> {
  return {
    "document.list": (_, { answer }) =>
      answer({
        documents: [...engine.documents.values()].map(({ body, ...doc }) => ({
          ...doc,
          preview:
            doc.preview ||
            (body
              .split("\n")
              .find((line) => line.trim() && !line.startsWith("#"))
              ?.slice(0, 180) ??
              ""),
        })),
        // The user's day on their own clock, as the engine says it, never the UTC one.
        today: dayKeyOf(new Date()),
      }),
    "document.get": ({ id }, { answer }) => answer({ document: engine.documents.get(id) }),
    "document.read": ({ id }, { answer }) => {
      const doc = engine.documents.get(id);
      if (doc) doc.read_at ??= Date.now() / 1000;
      answer({ read_at: doc?.read_at ?? Date.now() / 1000 });
    },
  };
}
