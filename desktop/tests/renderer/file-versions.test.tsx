// Versions of one file in a chat: each card opens its own version, and the pane follows the newest.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { engineDoes, openFromRail, openTeammateSession, sessionLog } from "./open-session";
import { NOTES, openPane, paneShows } from "./file-cards-world";

const PLAN = "Storyboard: one line for each slide";
const DECK = "The finished deck, every slide written";

const STORYBOARD: ArtifactView = {
  ...NOTES,
  id: "deck-storyboard",
  name: "Acme deck.md",
  size: PLAN.length,
  digest: "d-storyboard",
  source_path: "work/Acme deck.md",
  reply_id: 2,
  created_at: 1791696600,
};
const FINISHED: ArtifactView = {
  ...STORYBOARD,
  id: "deck-finished",
  size: DECK.length,
  digest: "d-finished",
  reply_id: 4,
  created_at: 1791697200,
};

function publish(engine: FakeEngine, sessionId: string, file: ArtifactView, words: string) {
  const earlier = [...engine.publishedFiles.entries()];
  engine.publishedFiles.clear();
  engine.publishedFiles.set(file.id, { ...file, session_id: sessionId });
  for (const [id, each] of earlier) engine.publishedFiles.set(id, each);
  engine.publishedBytes.set(file.id, new TextEncoder().encode(words));
}

const cardsNamed = (name: string) => within(sessionLog()).getAllByRole("group", { name });
function deckCard(nth: number): HTMLElement {
  const found = cardsNamed("Acme deck.md")[nth];
  if (!found) throw new Error(`no card ${nth} for the deck`);
  return found;
}
const pressOpen = (cardOf: HTMLElement) =>
  within(cardOf).getByRole("button", { name: "Open preview" });

async function storyboardThenDeck() {
  const engine = new FakeEngine();
  const { user, messageBox } = await openTeammateSession(engine);
  await user.type(messageBox(), "Make the Acme deck{Enter}");
  const first = await engine.nextRun();
  publish(engine, first.sessionId, STORYBOARD, PLAN);
  await engineDoes(() =>
    first.send("", { type: "attachment", attachment: { path: STORYBOARD.id, alt: "" } }),
  );
  await engineDoes(() => first.complete());
  await waitFor(() => expect(within(openPane()).getByText(PLAN)).toBeInTheDocument());

  await user.type(messageBox(), "Looks good, build it{Enter}");
  const second = await engine.nextRun();
  publish(engine, second.sessionId, FINISHED, DECK);
  await engineDoes(() =>
    second.send("", { type: "attachment", attachment: { path: FINISHED.id, alt: "" } }),
  );
  await engineDoes(() => second.complete());
  return { engine, user };
}

describe("versions of one file", () => {
  it("the pane showing a file moves to the newer version Atlas sends of it", async () => {
    const { user } = await storyboardThenDeck();

    await waitFor(() => expect(within(openPane()).getByText(DECK)).toBeInTheDocument());
    expect(within(openPane()).queryByText(PLAN)).not.toBeInTheDocument();
    await user.click(paneShows());
    expect(await screen.findAllByRole("menuitem")).toHaveLength(1);
  });

  it("a card opens exactly its own version, an older one included", async () => {
    const { user } = await storyboardThenDeck();
    await waitFor(() => expect(within(openPane()).getByText(DECK)).toBeInTheDocument());

    await user.click(pressOpen(deckCard(0)));

    await waitFor(() => expect(within(openPane()).getByText(PLAN)).toBeInTheDocument());
    expect(within(openPane()).queryByText(DECK)).not.toBeInTheDocument();
  });

  it("a path two answers sent opens, from each answer's card, that answer's version", async () => {
    const engine = new FakeEngine();
    publish(engine, "acme", STORYBOARD, PLAN);
    publish(engine, "acme", FINISHED, DECK);
    engine.seed(
      "acme",
      [
        ["rep", "Make the Acme deck"],
        ["atlas", "The storyboard.\n\nMEDIA:work/Acme deck.md\n"],
        ["rep", "Looks good, build it"],
        ["atlas", "The deck.\n\nMEDIA:work/Acme deck.md\n"],
      ],
      "Acme",
    );
    const { user } = await openMainWindow({ engine });
    await openFromRail("Acme");

    await waitFor(() => expect(cardsNamed("Acme deck.md")).toHaveLength(2));
    await user.click(await within(deckCard(0)).findByRole("button", { name: "Open preview" }));
    await waitFor(() => expect(within(openPane()).getByText(PLAN)).toBeInTheDocument());

    await user.click(pressOpen(deckCard(1)));
    await waitFor(() => expect(within(openPane()).getByText(DECK)).toBeInTheDocument());
  });

  it("a live answer's card shows the version it just published from a path, not the one before", async () => {
    const engine = new FakeEngine();
    publish(engine, "acme", STORYBOARD, PLAN);
    engine.seed(
      "acme",
      [
        ["rep", "Make the Acme deck"],
        ["atlas", "The storyboard.\n\nMEDIA:work/Acme deck.md\n"],
      ],
      "Acme",
    );
    const { user } = await openMainWindow({ engine });
    await openFromRail("Acme");
    await waitFor(() => expect(cardsNamed("Acme deck.md")).toHaveLength(1));

    await user.type(
      screen.getByRole("textbox", { name: "Message Atlas" }),
      "Looks good, build it{Enter}",
    );
    const run = await engine.nextRun();
    publish(engine, run.sessionId, FINISHED, DECK);
    await engineDoes(() =>
      run.send("", { type: "attachment", attachment: { path: "work/Acme deck.md", alt: "" } }),
    );

    await waitFor(() => expect(cardsNamed("Acme deck.md")).toHaveLength(2));
    await user.click(await within(deckCard(1)).findByRole("button", { name: "Open preview" }));
    await waitFor(() => expect(within(openPane()).getByText(DECK)).toBeInTheDocument());
  });

  it("editing a file and sending the newer copy in one reply never shows the superseded draft below it", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Pull my RL notes into Markdown{Enter}");
    const run = await engine.nextRun();
    const draft: ArtifactView = {
      ...NOTES,
      id: "rl-notes-v1",
      name: "Obsidian RL reading list and notes.md",
      size: 16,
      digest: "d-rl-v1",
      source_path: null,
      reply_id: 2,
      created_at: 1791696600,
    };
    const fixed: ArtifactView = {
      ...draft,
      id: "rl-notes-v2",
      size: 17,
      digest: "d-rl-v2",
      created_at: 1791696608,
    };
    const canvas: ArtifactView = {
      ...NOTES,
      id: "rl-canvas-v1",
      name: "RL knowledge graph.canvas.tsx",
      kind: "canvas",
      media_type: "text/plain",
      source_path: null,
      reply_id: 2,
      created_at: 1791696610,
    };
    publish(engine, run.sessionId, draft, "draft typo link");
    publish(engine, run.sessionId, fixed, "fixed clean link");
    publish(engine, run.sessionId, canvas, "export default function App() { return null; }");
    await engineDoes(() =>
      run.send("", { type: "attachment", attachment: { path: fixed.id, alt: "" } }),
    );
    await engineDoes(() => run.send("I pulled the saved links into one Markdown file."));
    await engineDoes(() => run.complete());

    await waitFor(() =>
      expect(cardsNamed("Obsidian RL reading list and notes.md")).toHaveLength(1),
    );
    await waitFor(() => expect(cardsNamed("RL knowledge graph.canvas.tsx")).toHaveLength(1));
    expect(within(openPane()).getByText("fixed clean link")).toBeInTheDocument();
  });
});
