// Atlas's reaction on the user's message: one emoji as a pill on their bubble, live and when the
// chat is opened again, gone when Atlas reacts with the same emoji again.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

const pill = (emoji: string) =>
  within(sessionLog()).queryByRole("img", { name: `Atlas reacted ${emoji}` });

it("a reaction shows as a pill on the user's message and goes when Atlas takes it off", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Thanks, that worked!{Enter}");
  const run = await engine.nextRun();
  const messageId = engine.repMessageIds(run.sessionId)[0] ?? -1;

  await engineDoes(() => run.react(messageId, "❤️"));
  await engineDoes(() => run.complete(""));

  const yours = within(sessionLog()).getByText("Thanks, that worked!").closest("article");
  await waitFor(() => expect(pill("❤️")).toBeInTheDocument());
  expect(yours).toContainElement(pill("❤️"));

  await user.type(messageBox(), "Never mind{Enter}");
  const next = await engine.nextRun();
  await engineDoes(() => next.react(messageId, null));

  expect(pill("❤️")).not.toBeInTheDocument();
});

it("a reaction on a message sent while Atlas worked shows on it, live and opened again", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Check Acme{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => engine.title(run.sessionId, "Check Acme"));
  await user.type(messageBox(), "Thanks!{Enter}");
  await waitFor(() => expect(run.corrections).toEqual(["Thanks!"]));
  const [thanks] = run.parts.flatMap((part) => (part.kind === "correction" ? [part] : []));

  await engineDoes(() => run.react(thanks?.message_id ?? -1, "❤️"));
  await engineDoes(() => run.complete(""));

  await waitFor(() => expect(pill("❤️")).toBeInTheDocument());
  await openFromRail("Home");
  await openFromRail("Check Acme");
  expect(await screen.findByRole("img", { name: "Atlas reacted ❤️" })).toBeInTheDocument();
});

it("a chat opened again shows the reaction kept on the user's message", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Booked the demo"]], "Acme");
  const booked = engine.repMessageIds("acme")[0] ?? -1;
  engine.react("acme", booked, "🎉");
  await openSessionPage(engine);

  await openFromRail("Acme");

  expect(await screen.findByRole("img", { name: "Atlas reacted 🎉" })).toBeInTheDocument();
});
