// Web pages Atlas made are served sealed for the side pane's frame: each on its own atlas-page:
// address, under a policy that loads nothing from anywhere and reaches no network.
import { describe, expect, it } from "vitest";
import { SealedPages } from "../../src/main/sealed-pages";

const PAGE = "<!doctype html><title>Acme pilot</title><script>document.title='ran'</script>";

const NO_ORIGINS = { connect: [], resource: [] };

const directives = (policy: string | null) =>
  Object.fromEntries(
    (policy ?? "").split(";").map((part) => {
      const [name = "", ...values] = part.trim().split(/\s+/);
      return [name, values];
    }),
  );

describe("sealed pages", () => {
  it("serves a page on its own atlas-page: address, as HTML, under the sealed policy", async () => {
    let next = 0;
    const pages = new SealedPages({ newId: () => `page-${++next}` });

    const url = pages.serve(PAGE);
    const response = pages.respond(url);

    expect(url).toBe("atlas-page://page-1/");
    expect(response.status).toBe(200);
    expect(response.headers.get("Content-Type")).toBe("text/html; charset=utf-8");
    expect(await response.text()).toBe(PAGE);
    const policy = directives(response.headers.get("Content-Security-Policy"));
    expect(policy["default-src"]).toEqual(["'none'"]);
    expect(policy["script-src"]).toEqual(["'unsafe-inline'"]);
    expect(policy["connect-src"]).toBeUndefined();
    expect(policy["form-action"]).toEqual(["'none'"]);
    expect(policy["webrtc"]).toEqual(["'block'"]);
  });

  it("answers nothing for an address it never served, and keeps only the newest pages", () => {
    let next = 0;
    const pages = new SealedPages({ newId: () => `page-${++next}` });
    const first = pages.serve(PAGE);
    for (let i = 0; i < 16; i++) pages.serve(PAGE);

    expect(pages.respond("atlas-page://other/").status).toBe(404);
    expect(pages.respond(first).status).toBe(404);
    expect(pages.respond("atlas-page://page-17/").status).toBe(200);
  });

  it("serves every app card a chat opens at once, however many, past the other pages' cap", () => {
    const pages = new SealedPages();
    const apps = Array.from({ length: 200 }, (_, i) =>
      pages.serveApp(`${PAGE}<p>${i}</p>`, NO_ORIGINS),
    );
    for (let i = 0; i < 20; i++) pages.serve(PAGE);

    expect(apps.map((url) => pages.respond(url).status)).toEqual(apps.map(() => 200));
  });

  it("gives cards of the same app one address, kept until each card's frame has loaded it", () => {
    const pages = new SealedPages();
    const first = pages.serveApp(PAGE, NO_ORIGINS);
    const second = pages.serveApp(PAGE, NO_ORIGINS);

    expect(second).toBe(first);
    expect(pages.serveApp(PAGE, { connect: ["https://api.crm.example"], resource: [] })).not.toBe(
      first,
    );
    expect(pages.respond(first).status).toBe(200);
    expect(pages.respond(second).status).toBe(200);
  });

  it("keeps a loaded app page for its frame to reload, and drops the oldest loaded ones", () => {
    const pages = new SealedPages();
    const first = pages.serveApp(`${PAGE}<p>first</p>`, NO_ORIGINS);
    pages.respond(first);

    expect(pages.respond(first).status).toBe(200);
    for (let i = 0; i < 70; i++) pages.respond(pages.serveApp(`${PAGE}<p>${i}</p>`, NO_ORIGINS));
    expect(pages.respond(first).status).toBe(404);
  });

  it("drops an app page no frame ever loaded once it has waited too long", () => {
    let now = 0;
    const pages = new SealedPages({ now: () => now });
    const unloaded = pages.serveApp(`${PAGE}<p>gone</p>`, NO_ORIGINS);

    now += 10 * 60_000;
    pages.serveApp(PAGE, NO_ORIGINS);

    expect(pages.respond(unloaded).status).toBe(404);
  });

  it("lets an MCP App's page reach and load from only the https origins it declared", async () => {
    const pages = new SealedPages();

    const url = pages.serveApp(PAGE, {
      connect: ["https://api.crm.example", "http://plain.example", "https://*.crm.example"],
      resource: ["https://cdn.crm.example", "'unsafe-eval'", "https://x.example; script-src *"],
    });

    const policy = directives(pages.respond(url).headers.get("Content-Security-Policy"));
    expect(policy["default-src"]).toEqual(["'none'"]);
    expect(policy["connect-src"]).toEqual(["https://api.crm.example", "https://*.crm.example"]);
    expect(policy["script-src"]).toEqual(["'unsafe-inline'", "https://cdn.crm.example"]);
    expect(policy["style-src"]).toEqual(["'unsafe-inline'", "https://cdn.crm.example"]);
    expect(policy["img-src"]).toEqual(["data:", "blob:", "https://cdn.crm.example"]);
    expect(policy["form-action"]).toEqual(["'none'"]);
    expect(policy["frame-src"]).toEqual(["'none'"]);
  });

  it("an MCP App that declares nothing is sealed like any page", () => {
    const pages = new SealedPages();

    const policy = directives(
      pages
        .respond(pages.serveApp(PAGE, { connect: [], resource: [] }))
        .headers.get("Content-Security-Policy"),
    );
    expect(policy["connect-src"]).toBeUndefined();
    expect(policy["script-src"]).toEqual(["'unsafe-inline'"]);
  });

  it("refuses a page too large to keep in memory", () => {
    const pages = new SealedPages();
    expect(() => pages.serve("x".repeat(6 * 1024 * 1024))).toThrow();
  });
});
