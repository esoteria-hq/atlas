// A used start's key drops the peek of what it made and says only when it last made something.
import { describe, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import type { DocSummary } from "../../src/renderer/api/documents";
import { type AreaId } from "../../src/renderer/app/work/areas";
import { boardShelves } from "../../src/renderer/app/work/board";
import { lastMadeOf } from "../../src/renderer/app/work/starter-order";
import { emptyReads, file, NOW } from "./board-fixtures";

const SECONDS = NOW / 1000;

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

/** The seed's world: each chat, its files and the documents its written files are. */
function world() {
  const files: ArtifactView[] = [];
  const documents: DocSummary[] = [];
  const chats = SEEDED.map((chat, n) => {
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
          origin: { area: chat.area },
          attachment: { session, file: id },
        });
    });
    return { id: session, area: chat.area, starter: chat.starter };
  });
  return { files, documents, chats };
}

describe("a used start's made thing", () => {
  const { files, documents, chats } = world();

  it.each(SEEDED.map((chat) => [chat.area, chat.starter] as const))(
    "%s: what %s last made is a card on the same area's board",
    (areaId, starterId) => {
      const here = chats.filter((one) => one.area === areaId);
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
      // The document it shows: the newest written in a chat started with it.
      const its = new Set(here.filter((one) => one.starter === starterId).map((chat) => chat.id));
      const newest = documents
        .filter((doc) => its.has(doc.attachment?.session ?? ""))
        .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))[0];
      expect(newest).toBeDefined();
      expect(reads.has(newest?.id ?? "") || pieces.has(newest?.attachment?.file ?? "")).toBe(true);
    },
  );
});
