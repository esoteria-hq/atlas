// Rich GitHub PR link cards in assistant replies and user chat messages.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  parseStandalonePrUrl,
  splitStandalonePrLinks,
} from "../../src/renderer/app/session/pr-links";
import { FakeEngine } from "./fake-engine";
import { openFromRail, openSessionPage, sessionLog } from "./open-session";

describe("pr-links parser", () => {
  it("parses standalone GitHub PR URLs and rejects inline or non-PR URLs", () => {
    expect(parseStandalonePrUrl("https://github.com/acme/atlas/pull/42")).toEqual({
      url: "https://github.com/acme/atlas/pull/42",
      owner: "acme",
      repo: "atlas",
      number: 42,
    });
    expect(parseStandalonePrUrl("  https://www.github.com/acme/atlas/pull/42/  ")).toEqual({
      url: "https://www.github.com/acme/atlas/pull/42/",
      owner: "acme",
      repo: "atlas",
      number: 42,
    });
    expect(parseStandalonePrUrl("Check https://github.com/acme/atlas/pull/42")).toBeNull();
    expect(parseStandalonePrUrl("https://github.com/acme/atlas/issues/42")).toBeNull();
    expect(parseStandalonePrUrl("https://github.com/../atlas/pull/42")).toBeNull();
  });

  it("splits standalone PR lines while ignoring URLs inside fenced code blocks", () => {
    const md = [
      "Here is the pull request:",
      "",
      "https://github.com/acme/atlas/pull/42",
      "",
      "```",
      "https://github.com/acme/atlas/pull/99",
      "```",
      "",
      "And inline: https://github.com/acme/atlas/pull/100",
    ].join("\n");

    const parts = splitStandalonePrLinks(md);
    expect(parts).toHaveLength(3);
    expect(parts[0]).toEqual({ kind: "text", text: "Here is the pull request:\n" });
    expect(parts[1]).toEqual({
      kind: "pr",
      target: {
        url: "https://github.com/acme/atlas/pull/42",
        owner: "acme",
        repo: "atlas",
        number: 42,
      },
    });
    expect(parts[2]?.kind).toBe("text");
    if (parts[2]?.kind === "text") {
      expect(parts[2].text).toContain("https://github.com/acme/atlas/pull/99");
      expect(parts[2].text).toContain("And inline: https://github.com/acme/atlas/pull/100");
    }
  });
});

describe("PrLinkCard in chat", () => {
  it("renders rich PR metadata in assistant replies and keeps inline PR URLs as links", async () => {
    const engine = new FakeEngine();
    engine.cloud.prPreviews.set("acme/atlas#42", {
      owner: "acme",
      repo: "atlas",
      number: 42,
      title: "Add security key guard",
      state: "open",
      author: "octocat",
      head_branch: "feat/otp-guard",
      base_branch: "main",
      additions: 128,
      deletions: 14,
      url: "https://github.com/acme/atlas/pull/42",
    });
    engine.cloud.prPreviews.set("acme/atlas#43", {
      owner: "acme",
      repo: "atlas",
      number: 43,
      title: "Ship merged fix",
      state: "merged",
      author: "dana",
      head_branch: "fix/layout",
      base_branch: "main",
      additions: 20,
      deletions: 8,
      url: "https://github.com/acme/atlas/pull/43",
    });
    engine.seed(
      "pr-chat",
      [
        ["rep", "Share the PRs"],
        [
          "atlas",
          [
            "Ready for review:",
            "",
            "https://github.com/acme/atlas/pull/42",
            "",
            "https://github.com/acme/atlas/pull/43",
            "",
            "Also see inline https://github.com/acme/atlas/pull/44 for history.",
          ].join("\n"),
        ],
      ],
      "PR links chat",
    );

    await openSessionPage(engine);
    await openFromRail("PR links chat");

    await waitFor(() =>
      expect(within(sessionLog()).getByText("Add security key guard")).toBeVisible(),
    );

    const cards = [...sessionLog().querySelectorAll<HTMLAnchorElement>("[data-pr-link-card]")];
    expect(cards).toHaveLength(2);

    const [openCard, mergedCard] = cards;
    if (!openCard || !mergedCard) throw new Error("expected two PR cards");

    expect(openCard).toHaveAttribute("href", "https://github.com/acme/atlas/pull/42");
    expect(within(openCard).getByText("Open")).toBeVisible();
    expect(within(openCard).getByText("acme/atlas #42")).toBeVisible();
    expect(within(openCard).getByText("@octocat")).toBeVisible();
    expect(within(openCard).getByText("feat/otp-guard -> main")).toBeVisible();
    expect(within(openCard).getByText("+128")).toBeVisible();
    expect(within(openCard).getByText("-14")).toBeVisible();

    expect(within(mergedCard).getByText("Merged")).toBeVisible();
    expect(within(mergedCard).getByText("Ship merged fix")).toBeVisible();

    // Inline PR URL remains a normal link, not a card.
    const inlineLink = within(sessionLog()).getByRole("link", {
      name: "https://github.com/acme/atlas/pull/44",
    });
    expect(inlineLink).not.toHaveAttribute("data-pr-link-card");
  });

  it("renders a PR link card for standalone PR URLs sent by the user", async () => {
    const engine = new FakeEngine();
    engine.cloud.prPreviews.set("acme/atlas#77", {
      owner: "acme",
      repo: "atlas",
      number: 77,
      title: "Draft checkout guard",
      state: "draft",
      author: "alex",
      head_branch: "wip/checkout",
      base_branch: "main",
      additions: 54,
      deletions: 3,
      url: "https://github.com/acme/atlas/pull/77",
    });
    engine.seed(
      "user-pr-chat",
      [
        ["rep", "https://github.com/acme/atlas/pull/77"],
        ["atlas", "Looking at it now."],
      ],
      "User PR",
    );

    await openSessionPage(engine);
    await openFromRail("User PR");

    const userArticle = sessionLog().querySelector<HTMLElement>('article[data-role="rep"]');
    if (!userArticle) throw new Error("expected user article");
    await waitFor(() =>
      expect(within(userArticle).getByText("Draft checkout guard")).toBeVisible(),
    );
    const card = userArticle.querySelector<HTMLAnchorElement>("[data-pr-link-card]");
    expect(card).toHaveAttribute("href", "https://github.com/acme/atlas/pull/77");
    expect(within(userArticle).getByText("Draft")).toBeVisible();
    expect(within(userArticle).getByText("acme/atlas #77")).toBeVisible();
  });

  it("falls back to a clean minimal card when unauthenticated or RPC fails", async () => {
    const engine = new FakeEngine();
    engine.handlers["github.pr_preview"] = (_params, { refuse }) =>
      refuse({ code: -32000, message: "offline" });
    engine.seed(
      "offline-pr-chat",
      [
        ["rep", "Review this"],
        ["atlas", "https://github.com/acme/private-repo/pull/901"],
      ],
      "Offline PR",
    );

    await openSessionPage(engine);
    await openFromRail("Offline PR");

    await waitFor(() => expect(engine.calls).toContain("github.pr_preview"));
    const card = sessionLog().querySelector<HTMLAnchorElement>("[data-pr-link-card]");
    if (!card) throw new Error("expected fallback PR card");
    expect(card).toHaveAttribute("href", "https://github.com/acme/private-repo/pull/901");
    expect(within(card).getByText("acme/private-repo #901")).toBeVisible();
    expect(within(card).queryByRole("alert")).toBeNull();
  });
});
