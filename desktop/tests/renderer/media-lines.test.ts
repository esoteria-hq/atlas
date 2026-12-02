// The files an answer names on MEDIA: lines, split out of its words.
import { describe, expect, it } from "vitest";
import { mediaPaths, splitMedia, withoutMedia } from "../../src/renderer/components/media-lines";
import { normalPath } from "../../src/renderer/lib/cloud-path";

describe("MEDIA: lines in an answer", () => {
  it("splits an answer into its words and runs of the files it names, in order", () => {
    expect(splitMedia("Ready:\n\nMEDIA:work/a.pdf\nMEDIA:work/b.xlsx\n\nAnything else?")).toEqual([
      { kind: "words", text: "Ready:\n" },
      { kind: "files", paths: ["work/a.pdf", "work/b.xlsx"] },
      { kind: "words", text: "\nAnything else?" },
    ]);
  });

  it("leaves a MEDIA: line inside a code fence, and one with no path, as words", () => {
    const text = "```\nMEDIA:work/a.pdf\n```\nMEDIA:";
    expect(mediaPaths(text)).toEqual([]);
    expect(withoutMedia(text)).toBe(text);
  });

  it("while streaming, waits for a last line that is or may become a MEDIA: line", () => {
    expect(splitMedia("Ready:\nMED", true)).toEqual([{ kind: "words", text: "Ready:" }]);
    expect(splitMedia("Ready:\nMEDIA:work/a.p", true)).toEqual([{ kind: "words", text: "Ready:" }]);
    expect(splitMedia("Ready:\nMEDIA:work/a.pdf\n", true)).toEqual([
      { kind: "words", text: "Ready:" },
      { kind: "files", paths: ["work/a.pdf"] },
    ]);
  });

  it("gives the words alone, for Copy and pages without cards", () => {
    expect(withoutMedia("Ready.\n\nMEDIA:work/a.pdf\n\nThanks.")).toBe("Ready.\n\nThanks.");
  });
});

describe("a MEDIA: path's spelling", () => {
  it("is the one a published file records, however Atlas wrote it", () => {
    const task = `/data/tasks/${"a".repeat(64)}`;
    expect(normalPath("./work/report.pdf")).toBe("work/report.pdf");
    expect(normalPath("work//sub/report.pdf/")).toBe("work/sub/report.pdf");
    expect(normalPath(`${task}/downloads/q3.csv`)).toBe("downloads/q3.csv");
    expect(normalPath("/work/sub/work/report.pdf")).toBe("work/sub/work/report.pdf");
    expect(mediaPaths("MEDIA:./work/a.pdf\nMEDIA:work/a.pdf")).toEqual(["work/a.pdf"]);
    expect(normalPath("/data/home/chats/Acme//report.pdf")).toBe("~/chats/Acme/report.pdf");
  });

  it("leaves a MEDIA: line in a tilde fence as words, and a tilde fence open through backticks", () => {
    expect(mediaPaths("~~~\nMEDIA:work/a.pdf\n~~~\nMEDIA:work/b.pdf")).toEqual(["work/b.pdf"]);
    expect(mediaPaths("~~~\n```\nMEDIA:work/a.pdf\n~~~")).toEqual([]);
  });
});

describe("strict fences and paths", () => {
  it("rewrites only a task folder's own full path", () => {
    expect(normalPath("/tmp/work/report.pdf")).toBe("/tmp/work/report.pdf");
    expect(normalPath("/home/rep/projects/a.txt")).toBe("/home/rep/projects/a.txt");
  });

  it("closes a fence only on its own kind, at least as long, with nothing after it", () => {
    expect(mediaPaths("````\n```\nMEDIA:work/a.pdf\n````\nMEDIA:work/b.pdf")).toEqual([
      "work/b.pdf",
    ]);
    expect(mediaPaths("```\n```python\nMEDIA:work/a.pdf\n```\nMEDIA:work/b.pdf")).toEqual([
      "work/b.pdf",
    ]);
  });
});
