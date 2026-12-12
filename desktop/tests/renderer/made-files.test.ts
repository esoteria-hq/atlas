// Live published-file claiming on answers without a stored id yet.
import { describe, expect, it } from "vitest";
import { createMadeFiles } from "../../src/renderer/store/made-files";

describe("createMadeFiles", () => {
  it("keeps previously claimed files when the same live reply claims again", () => {
    const madeFiles = createMadeFiles();
    const first = { id: "f1", replyId: "s10" };
    const second = { id: "f2", replyId: "s10" };

    expect(madeFiles.claim("m2", [first], new Set())).toEqual([first]);
    expect(madeFiles.claim("m2", [first], new Set())).toEqual([]);
    expect(madeFiles.$claims.get().m2).toEqual(["f1"]);

    expect(madeFiles.claim("m2", [second, first], new Set())).toEqual([second]);
    expect(madeFiles.$claims.get().m2).toEqual(["f1", "f2"]);
  });

  it("never lets a later live reply claim files already claimed by an earlier live reply", () => {
    const madeFiles = createMadeFiles();
    const first = { id: "f1", replyId: "s2" };
    const second = { id: "f2", replyId: "s10" };

    expect(madeFiles.claim("m2", [first], new Set())).toEqual([first]);
    expect(madeFiles.claim("m4", [second, first], new Set())).toEqual([second]);
    expect(madeFiles.$claims.get()).toEqual({ m2: ["f1"], m4: ["f2"] });
  });
});
