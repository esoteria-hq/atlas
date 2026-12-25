import { mkdtempSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it } from "vitest";
import { writingPreferences } from "../../src/main/writing-preferences";

const fresh = () => join(mkdtempSync(join(tmpdir(), "atlas-writing-")), "desktop-state.json");
const notes = { apps: "Notes", spellings: "atlas labs => Atlas Labs" };

it("keeps dictation literal unless the user named the exact Mac app", () => {
  const path = fresh();
  const open = () => writingPreferences({ platform: "darwin", owner: () => "first", path });
  const settings = open();
  const said = "Meet Tuesday, sorry, Thursday at three.";
  expect(settings.read()).toEqual({ apps: "", spellings: "" });
  expect(settings.polish(said, "Notes")).toBe(said);
  expect(settings.save(notes)).toBeNull();
  expect(open().read()).toEqual(notes);
  expect(open().polish(said, "notes")).toBe("Meet Thursday at three.");
  expect(settings.polish(said, "Notes Beta")).toBe(said);
  expect(settings.polish(said, "")).toBe(said);
});

it("rejects malformed, duplicate, hidden and oversized settings without overwriting saved choices", () => {
  const settings = writingPreferences({ platform: "darwin", owner: () => "first", path: fresh() });
  settings.read();
  expect(settings.save(notes)).toBeNull();
  for (const bad of [
    null,
    [],
    { apps: ["Notes"], spellings: "" },
    ...[
      "*",
      " Notes \nnotes",
      "a".repeat(81),
      "Mail\u202e",
      "Notes\u0000",
      Array.from({ length: 33 }, (_, i) => "App" + i).join("\n"),
    ].map((apps) => ({ ...notes, apps })),
    ...[
      "only a name",
      "a => b => c",
      "first => ",
      " => missing",
      "a => b\nA => c",
      "name => \u200b",
      "a".repeat(81) + " => b",
      "hi => " + "x".repeat(81),
      Array.from({ length: 65 }, (_, i) => "name" + i + " => Name" + i).join("\n"),
    ].map((spellings) => ({ ...notes, spellings })),
  ]) {
    expect(settings.save(bad)).toBeTypeOf("string");
    expect(settings.read()).toEqual(notes);
  }
});

it("doesn't share a draft, save or edit across accounts or platforms, and erases on sign-out", async () => {
  const path = fresh();
  writeFileSync(path, JSON.stringify({ sounds: false }));
  let owner: string | null = "first";
  const settings = writingPreferences({ platform: "darwin", owner: () => owner, path });
  settings.read();
  expect(settings.save({ ...notes, extra: "not a setting" })).toBeNull();
  if (process.platform !== "win32") expect(statSync(path).mode & 0o777).toBe(0o600);
  expect(readFileSync(path, "utf8")).not.toContain("not a setting");
  const windows = writingPreferences({ platform: "win32", owner: () => owner, path });
  expect(windows.read()).toBeNull();
  expect(windows.save(notes)).toBeTypeOf("string");
  const said = "Meet Tuesday, sorry, Friday.";
  expect(windows.polish(said, "Notes")).toBe(said);
  owner = "second";
  expect(settings.save(notes)).toBeTypeOf("string");
  expect(settings.read()).toEqual({ apps: "", spellings: "" });
  expect(settings.polish(said, "Notes")).toBe(said);
  owner = null;
  expect(settings.read()).toBeNull();
  expect(settings.save(notes)).toBeTypeOf("string");
  await settings.forget();
  await settings.forget();
  expect(readFileSync(path, "utf8")).not.toContain("Atlas Labs");
  expect(readFileSync(path, "utf8")).toContain('"sounds": false');
  owner = "first";
  expect(settings.read()).toEqual({ apps: "", spellings: "" });
});

it("treats damaged preferences as off and refuses an unwritable save", () => {
  const path = fresh();
  writeFileSync(
    path,
    JSON.stringify({ writing: { owner: "first", draft: { ...notes, spellings: "bad" } } }),
  );
  const open = (file: string) =>
    writingPreferences({ platform: "darwin", owner: () => "first", path: file });
  const settings = open(path);
  expect(settings.read()).toEqual({ apps: "", spellings: "" });
  const said = "Tuesday, sorry, Friday.";
  expect(settings.polish(said, "Notes")).toBe(said);
  const blocked = open(join(path, "cannot-save.json"));
  blocked.read();
  expect(blocked.save(notes)).toBeTypeOf("string");
});

it("applies literal, whole, longest spellings once, preserving paragraphs and technical tokens", () => {
  const settings = writingPreferences({ platform: "darwin", owner: () => "first", path: fresh() });
  settings.read();
  expect(
    settings.save({
      apps: " Notes \r\nMail ",
      spellings:
        "atlas => Atlas\natlas labs => Atlas Labs\nasap => soon\nsoon => later\nc++ => C++\ncost => $5",
    }),
  ).toBeNull();
  expect(
    settings.polish(
      "Um, Meet at ATLAS LABS on Tuesday, sorry, Friday.\n\n\tUh, Write c++ code asap for cost.",
      "Mail",
    ),
  ).toBe("Meet at Atlas Labs on Friday.\n\n\tWrite C++ code soon for $5.");
  const said =
    "atlaslabs atlas.org atlas@mail.test x@atlas.org atlas-data /atlas #atlas \n\nI am sorry, Jill. It was Tuesday, sorry, not Thursday.\nUm,\nUh, really?";
  expect(settings.polish(said, "Notes")).toBe(said);
  expect(settings.polish("Meet at atlas", "Notes")).toBe("Meet at Atlas");
  expect(settings.save({ ...notes, apps: "" })).toBeNull();
  expect(settings.polish("atlas labs", "Mail")).toBe("atlas labs");
});

it("never collapses paragraphs, literal code or oversized dictation into a suggestion", () => {
  const settings = writingPreferences({ platform: "darwin", owner: () => "first", path: fresh() });
  settings.read();
  expect(settings.save({ apps: "Notes", spellings: "atlas => Atlas\na => Alphabet" })).toBeNull();
  for (const said of [
    "Tuesday, sorry,\nThursday.\r\nUm,\r\nMeet me.",
    "See `use atlas here`.",
    "Meet Tuesday, sorry, Thursday.com has the invite.",
    "atlas " + "x".repeat(16_384),
    "a ".repeat(6000),
  ])
    expect(settings.polish(said, "Notes")).toBe(said);
});
