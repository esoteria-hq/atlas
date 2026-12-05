// A used start's made thing is already a card on its area's board (DESIGN-ROUND-START-TILES 7.5,
// C4), so the key drops the peek of it and says only when it last made something. The world here
// is the demo run's seed (the pass's tools/seed-areas.py, AREA_CHATS: the chats started from
// Marketing, Finance and Operations, each with the files it sent), read the way the board reads it.
import { describe, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import type { DocSummary } from "../../src/renderer/api/documents";
import { type AreaId } from "../../src/renderer/app/work/areas";
import { boardShelves } from "../../src/renderer/app/work/board";
import type { StartedHere } from "../../src/renderer/app/work/started-here";
import { lastMadeOf } from "../../src/renderer/app/work/starter-order";
import { emptyReads, file, NOW } from "./board-fixtures";

const SECONDS = NOW / 1000;

/** The seed's chats: the area, the start pressed, and the files each sent, in order. */
const SEEDED: { area: AreaId; starter: string; files: string[] }[] = [
  {
    area: "marketing",
    starter: "advertising-campaigns",
    files: [
      "Q1 launch ad.png",
      "Q1 launch plan.pptx",
      "LinkedIn ad copy.md",
      "Who the ad is for.md",
    ],
  },
  {
    area: "marketing",
    starter: "social-content-performance",
    files: ["Which posts worked.md"],
  },
  {
    area: "finance",
    starter: "cash-forecast",
    files: ["13-week cash.pptx", "13-week cash forecast.md", "What moves the forecast.md"],
  },
  {
    area: "operations",
    starter: "vendor-risk",
    files: ["Fabrikam and Wingtip compared.md", "Offsite plan.md"],
  },
];

/** The seed's world: each chat's records, files and the documents its written files are. */
function world() {
  const files: ArtifactView[] = [];
  const documents: DocSummary[] = [];
  const records = SEEDED.map((chat, n) => {
    const at = SECONDS - (6 - n) * 3600;
    const session = `chat-${n}`;
    chat.files.forEach((name, k) => {
      const id = `f-${n}-${k}`;
      const picture = name.endsWith(".png");
      const written = name.endsWith(".md");
      files.push(
        file(id, name, session, {
          area: chat.area,
          created_at: at + 60 + k,
          ...(picture && { media_type: "image/png" }),
          ...(written && { kind: "markdown" }),
        }),
      );
      if (written)
        documents.push({
          id: `d-${id}`,
          kind: "document",
          title: name.replace(/\.md$/, ""),
          line: `First line of ${name}`,
          at: new Date((at + 60 + k) * 1000).toISOString(),
          forDate: "2026-11-13",
          readAt: null,
          session,
          area: chat.area,
          file: id,
        } as DocSummary);
    });
    const record: StartedHere = {
      id: `r-${n}`,
      area: chat.area,
      starterId: chat.starter,
      session,
      at: at * 1000,
    };
    return record;
  });
  return { files, documents, records };
}

describe("a used start's made thing (C4)", () => {
  const { files, documents, records } = world();

  it.each(SEEDED.map((chat) => [chat.area, chat.starter] as const))(
    "%s: what %s last made is a card on the same area's board",
    (areaId, starterId) => {
      const here = records.filter((one) => one.area === areaId);
      const made = lastMadeOf(starterId, here, documents, files);
      expect(made).not.toBeNull();
      const shelves = boardShelves(emptyReads(areaId, { files, documents }));
      const pieces = new Set(
        [...shelves.made, ...shelves.lists].flatMap((piece) => piece.versions.map((v) => v.id)),
      );
      const reads = new Set(shelves.reads.map((doc) => doc.id));
      if (made?.kind === "picture") {
        expect(pieces.has(made.file.id)).toBe(true);
        return;
      }
      // The document it shows: the newest written in a chat this start opened here.
      const chats = new Set(
        here.filter((one) => one.starterId === starterId).map((r) => r.session),
      );
      const newest = documents
        .filter((doc) => chats.has(doc.session ?? null))
        .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))[0];
      expect(newest).toBeDefined();
      expect(reads.has(newest?.id ?? "") || pieces.has(newest?.file ?? "")).toBe(true);
    },
  );
});
