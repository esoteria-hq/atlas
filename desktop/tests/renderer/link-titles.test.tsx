// Private link titles in chat bubbles and Atlas markdown replies.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const NOTION_URL = "https://www.notion.so/acme/Launch-Plan-0123456789abcdef0123456789abcdef";
const GITHUB_URL = "https://github.com/acme/atlas/pull/42";
const SLACK_URL = "https://acme.slack.com/archives/C0ENG/p1760000000000100";
const PUBLIC_URL = "https://example.com/docs";

describe("private link titles in chat", () => {
  it("resolves private links inside the user's bubble while preserving href and hover title", async () => {
    const engine = new FakeEngine();
    engine.cloud.linkTitles.set(NOTION_URL, {
      url: NOTION_URL,
      title: "Q4 Launch Plan",
      source: "notion",
    });
    engine.cloud.linkTitles.set(SLACK_URL, {
      url: SLACK_URL,
      title: "#engineering: Deployed v2",
      source: "slack",
    });
    const page = await openSessionPage(engine);

    await page.user.type(
      page.messageBox(),
      `Review ${NOTION_URL} and ${SLACK_URL} and ${PUBLIC_URL}{Enter}`,
    );
    const run = await engine.nextRun();
    await engineDoes(() => run.complete("On it."));

    const notionLink = await within(sessionLog()).findByRole("link", { name: "Q4 Launch Plan" });
    expect(notionLink).toHaveAttribute("href", NOTION_URL);
    expect(notionLink).toHaveAttribute("title", NOTION_URL);

    const slackLink = await within(sessionLog()).findByRole("link", {
      name: "#engineering: Deployed v2",
    });
    expect(slackLink).toHaveAttribute("href", SLACK_URL);
    expect(slackLink).toHaveAttribute("title", SLACK_URL);

    const publicLink = within(sessionLog()).getByRole("link", { name: PUBLIC_URL });
    expect(publicLink).toHaveAttribute("href", PUBLIC_URL);
    const titleCalls = engine.requests.filter((r) => r.method === "links.titles");
    expect(
      titleCalls.every((r) => !(r.params as { urls: string[] }).urls.includes(PUBLIC_URL)),
    ).toBe(true);
  });

  it("waits until streaming ends to resolve bare URLs in replies and keeps explicit labels", async () => {
    const engine = new FakeEngine();
    engine.cloud.linkTitles.set(GITHUB_URL, {
      url: GITHUB_URL,
      title: "Fix OAuth redirect (#42)",
      source: "github",
    });
    engine.cloud.linkTitles.set(NOTION_URL, {
      url: NOTION_URL,
      title: "Q4 Launch Plan",
      source: "notion",
    });
    const page = await openSessionPage(engine);

    await page.user.type(page.messageBox(), "Summarize the links{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() =>
      run.delta(`Bare: ${GITHUB_URL}\n\nExplicit: [the launch doc](${NOTION_URL})`),
    );

    expect(engine.calls).not.toContain("links.titles");

    await engineDoes(() => run.complete());

    const resolved = await within(sessionLog()).findByRole("link", {
      name: "Fix OAuth redirect (#42)",
    });
    expect(resolved).toHaveAttribute("href", GITHUB_URL);
    expect(resolved).toHaveAttribute("title", GITHUB_URL);

    const explicit = within(sessionLog()).getByRole("link", { name: "the launch doc" });
    expect(explicit).toHaveAttribute("href", NOTION_URL);
    expect(within(sessionLog()).queryByRole("link", { name: "Q4 Launch Plan" })).toBeNull();
  });

  it("falls back to raw URLs when links.titles omits or fails", async () => {
    const engine = new FakeEngine();
    engine.handlers["links.titles"] = (_params, { refuse }) =>
      refuse({ code: -32000, message: "unavailable" });
    const page = await openSessionPage(engine);

    await page.user.type(page.messageBox(), `Check ${GITHUB_URL}{Enter}`);
    const run = await engine.nextRun();
    await engineDoes(() => run.complete("Done."));

    await waitFor(() => expect(engine.calls).toContain("links.titles"));
    expect(within(sessionLog()).getByRole("link", { name: GITHUB_URL })).toHaveAttribute(
      "href",
      GITHUB_URL,
    );
  });
});
