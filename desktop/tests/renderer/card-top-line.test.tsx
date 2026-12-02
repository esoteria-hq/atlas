// Every card's top line says where the card came from, built in one place (`CardHead`,
// components/card-frame.tsx; GLOSSARY: Top line): its icon and, outside a chat, its routine, its app
// item, else its origin's words; its kind word ("Question", "Found") only when nothing names where
// it came from (docs/adr/2026-11-06-cards-say-each-thing-once.md). Never a lone icon (live
// 2026-11-07: a paused card from Atlas's own check showed the "i" and nothing else). Every origin, every kind
// word and every fix a paused card offers is listed, so a new one fails the typecheck until its
// top line is checked here.
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ExecutionOriginKind, StuckFix } from "../../src/contract/generated";
import { CARD_KIND, CardHead } from "../../src/renderer/components/card-frame";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const ORIGINS: Record<ExecutionOriginKind, true> = {
  routine: true,
  rep: true, // allow-word: rep (the stored origin kind)
  check: true,
  follow: true,
  event: true,
  connection: true,
};

/** The kind word each fix gives a paused card, which its top line leaves out once it names where
 * the work came from. */
const FIXES: Record<StuckFix, RegExp> = {
  connect: /^(Connect|Reconnect)$/,
  take_over: /^Sign-in$/,
  try_again: /^Retry$/,
};

const origins = Object.keys(ORIGINS) as ExecutionOriginKind[];

/** The top line's words beside its icon, each part on its own, its tag left out. */
function topLine(region: HTMLElement): string[] {
  const top = region.querySelector("[data-card-top]");
  if (!(top instanceof HTMLElement)) throw new Error("The card has no top line.");
  return [...top.children]
    .filter(
      (child) =>
        child.tagName !== "svg" &&
        child.getAttribute("aria-hidden") !== "true" &&
        !child.classList.contains("ml-auto"),
    )
    .map((child) => child.textContent?.trim() ?? "")
    .filter(Boolean);
}

describe("a card's top line", () => {
  for (const kind of Object.values(CARD_KIND)) {
    for (const origin of origins) {
      it(`a ${kind} card from ${origin} work names where it came from, not its kind`, () => {
        render(
          <div data-testid="card">
            <CardHead icon="info" kind={kind} from={{ origin: { kind: origin, id: "x" } }} />
          </div>,
        );

        const line = topLine(screen.getByTestId("card"));
        expect(line.length).toBeGreaterThan(0);
        expect(line).not.toContain(kind);
      });
    }

    it(`a ${kind} card from nowhere named says its kind`, () => {
      render(
        <div data-testid="card">
          <CardHead icon="info" kind={kind} />
        </div>,
      );

      expect(topLine(screen.getByTestId("card"))).toEqual([kind]);
    });
  }

  it("an app card keeps its kind beside its app", () => {
    render(
      <div data-testid="card">
        <CardHead icon="mail" source="Gmail" kind="Email" />
      </div>,
    );

    expect(topLine(screen.getByTestId("card"))).toEqual(["Gmail · Email"]);
  });

  for (const [fix, word] of Object.entries(FIXES)) {
    for (const origin of origins) {
      it(`a paused card waiting on ${fix} from ${origin} work is never a lone icon`, async () => {
        const engine = new FakeEngine();
        atlasWork(
          engine,
          "paused-work",
          {
            origin: { kind: origin, id: `${origin}:1` },
            title: "Main still red",
            needs_you: true,
            stuck_reason: "Atlas couldn't read why main is failing.",
            stuck_fix: fix as StuckFix,
            stuck_connector: fix === "connect" ? "github" : null,
          },
          { status: "waiting", wait_reason: "try-again" },
        );
        const { user } = await openMainWindow({ engine });
        await railTo(user, /^Needs you/);

        const card = await screen.findByRole("region", { name: "Main still red" });
        const line = topLine(card);
        expect(line.length).toBeGreaterThan(0);
        // Where it came from is named, so its kind word is left out.
        expect(line.some((words) => word.test(words))).toBe(false);
        // The pill says it is paused; the top line never says it again.
        expect(line).not.toContain("Paused");
        expect(within(card).getByText("Paused")).toBeVisible();
      });
    }
  }
});
