import { test } from "node:test";
import assert from "node:assert/strict";
import { gallery, requestWords, projects } from "../src/make/model";
const deck = {
  id: "1",
  session_id: "a",
  created_at: 1,
  name: "Revenue.pptx",
  kind: "office" as const,
};
test("group saves by owning conversation and filename, newest first", () => {
  const pieces = gallery(
    [
      deck,
      {
        ...deck,
        id: "2",
        session_id: "b",
        root_session_id: "a",
        created_at: 3,
      },
      { ...deck, id: "3", session_id: "c", created_at: 2 },
    ],
    [],
  );
  assert.deepEqual(
    pieces.map((p) => [p.kind, p.versions.map((v) => v.id)]),
    [
      ["deck", ["2", "1"]],
      ["deck", ["3"]],
    ],
  );
});
test("site attachments and deck storyboards stay out of Make gallery", () => {
  const site = {
    project: "  Field notes ",
    started_at: 1,
    artifacts: [{ file_id: "1" }],
  };
  assert.deepEqual(
    gallery([deck, { ...deck, id: "2", storyboard: true }], [site]),
    [],
  );
  assert.deepEqual(
    projects([site, { ...site, project: "", started_at: 2 }]).map(
      (p) => p.name,
    ),
    ["Field notes"],
  );
});
test("create prompt matches Atlas format and limits aspect ratio to pictures", () => {
  assert.equal(
    requestWords("picture", "  Blue sky ", "16:9"),
    "Make a picture: Blue sky Aspect ratio 16:9.",
  );
  assert.equal(requestWords("deck", "Sales", "9:16"), "Make a deck: Sales");
});
