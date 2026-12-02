// A deck's storyboard in the chat: its file card says it is the plan, and opens as any file.
import { within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { PROPOSAL, knownCard, openAcme } from "./file-cards-world";

describe("a deck's storyboard", () => {
  const PLAN: ArtifactView = {
    ...PROPOSAL,
    id: "plan",
    name: "recap.pptx",
    kind: "office",
    media_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    size: 33 * 1024,
    source_path: "work/recap.pptx",
    storyboard: true,
  };

  it("says on its card that it is the deck's plan, and opens as any file", async () => {
    await openAcme("Here's the plan.\n\nMEDIA:work/recap.pptx", [PLAN]);

    const plan = await knownCard("recap.pptx");
    expect(within(plan).getByText("Plan · Deck · 33 KB")).toBeInTheDocument();
    expect(within(plan).getByRole("button", { name: "Open preview" })).toBeInTheDocument();
  });

  it("the deck itself says only what it is", async () => {
    await openAcme("Here's the deck.\n\nMEDIA:work/recap.pptx", [{ ...PLAN, storyboard: false }]);

    expect(within(await knownCard("recap.pptx")).getByText("Deck · 33 KB")).toBeInTheDocument();
  });
});
