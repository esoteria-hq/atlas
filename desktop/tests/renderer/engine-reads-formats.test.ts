// The side pane shows the older and unusual formats from the engine's words of them
// (.scratch/files-and-documents/issues/06-read-old-and-unusual-formats.md).
import { describe, expect, it } from "vitest";
import { shownOf } from "../../src/renderer/api/engine-reads";

describe("the side pane's older and unusual formats", () => {
  it("shows an invite, a contact card and a zip's list as words", () => {
    expect(shownOf("invite.ics")?.kind).toBe("text");
    expect(shownOf("dan.vcf")?.kind).toBe("text");
    expect(shownOf("export.zip")).toMatchObject({ kind: "text", mediaType: "application/zip" });
  });

  it("shows an old Word or PowerPoint file as its modern kind's markdown", () => {
    expect(shownOf("terms.doc")?.kind).toBe("markdown");
    expect(shownOf("deck.ppt")?.kind).toBe("markdown");
  });
});
