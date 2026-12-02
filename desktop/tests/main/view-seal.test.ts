// The seal on a view's page (FIX-SPEC-R6 S36), so a later change fails loudly: the policy main
// serves an app page under, for a fixed pair of origin lists, is exactly this, and it shuts
// frames, forms, base addresses and WebRTC.
import { describe, expect, it } from "vitest";
import { SealedPages } from "../../src/main/sealed-pages";

const policyOf = (pages: SealedPages, url: string) =>
  pages.respond(url).headers.get("content-security-policy") ?? "";

describe("a view's sealed page", () => {
  it("is served under the one policy, opened to the origins it declared and no more", () => {
    const pages = new SealedPages();
    const url = pages.serveApp("<!doctype html><p>demo</p>", {
      connect: ["https://api.crm.example"],
      resource: ["https://cdn.crm.example"],
    });
    expect(policyOf(pages, url)).toMatchInlineSnapshot(
      `"default-src 'none'; script-src 'unsafe-inline' https://cdn.crm.example; style-src 'unsafe-inline' https://cdn.crm.example; img-src data: blob: https://cdn.crm.example; font-src data: https://cdn.crm.example; media-src data: blob: https://cdn.crm.example; connect-src https://api.crm.example; frame-src 'none'; form-action 'none'; base-uri 'none'; webrtc 'block'"`,
    );
  });

  it("shuts frames, forms, base addresses and WebRTC even with no origins at all", () => {
    const pages = new SealedPages();
    const policy = policyOf(pages, pages.serveApp("<p>demo</p>", { connect: [], resource: [] }));
    for (const shut of [
      "frame-src 'none'",
      "form-action 'none'",
      "base-uri 'none'",
      "webrtc 'block'",
    ])
      expect(policy).toContain(shut);
    expect(policy).not.toContain("connect-src");
  });
});
