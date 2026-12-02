// The command menu's Made group (FIX-SPEC-R6 S18, PO): five pieces at most, newest first, found by
// name or what was asked, read from what the window holds; Return opens the piece on Make.
import { QueryClient } from "@tanstack/react-query";
import { expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { openPiece, piecesForPalette } from "../../src/renderer/app/make";
import { createNavigator } from "../../src/renderer/store/nav";

const file = (n: number, name: string): ArtifactView => ({
  id: `f${n}`,
  task_id: "t",
  session_id: `s${n}`,
  reply_id: 1,
  name,
  kind: "image",
  media_type: "image/png",
  size: 1,
  digest: `d${n}`,
  created_at: 1_700_000_000 + n,
});

it("finds five pieces at most, newest first, and nothing for no words", () => {
  const queries = new QueryClient();
  const files = Array.from({ length: 7 }, (_, n) => file(n, `Harbour ${n}.png`));
  queries.setQueryData(["published-files", "all"], {
    files: [...files, file(9, "Dunes.png")],
    usedBytes: 0,
    limitBytes: 1,
    warning: false,
  });
  expect(piecesForPalette(queries, "harbour").map((row) => row.name)).toEqual([
    "Harbour 6",
    "Harbour 5",
    "Harbour 4",
    "Harbour 3",
    "Harbour 2",
  ]);
  expect(piecesForPalette(queries, "  ")).toEqual([]);
});

it("finds a made piece by what was asked", () => {
  const queries = new QueryClient();
  queries.setQueryData(["published-files", "all"], {
    files: [file(1, "Untitled.png")],
    usedBytes: 0,
    limitBytes: 1,
    warning: false,
  });
  queries.setQueryData(
    ["made-here"],
    [
      {
        id: "m",
        session: "s1",
        kind: "picture",
        ratio: "1:1",
        words: "a calm harbour",
        files: [],
        startedAt: 1,
      },
    ],
  );
  expect(piecesForPalette(queries, "calm")).toEqual([{ id: "m:picture", name: "Untitled" }]);
});

it("opens the piece on Make", () => {
  const navigator = createNavigator("home");
  openPiece(navigator, "m:picture");
  expect(navigator.$nav.get().section).toBe("make");
  expect(navigator.$nav.get().view?.piece).toBe("m:picture");
});
