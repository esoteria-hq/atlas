// The files a live answer made without naming them get cards at its end, as a reloaded answer
// shows the files made on it; a file kept on no answer is no answer's, live or reloaded.
import { within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { NOTES, ROCKET, knownCard } from "./file-cards-world";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

describe("a live answer's files", () => {
  it("leave out a file kept on no answer, as a coding job's end keeps its screenshots, as after a reload", async () => {
    // Four screenshots Atlas never sent showed under a live answer and were gone after a reload
    // (live run 2026-11-13-00-59-37-48501).
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Zip it up and send it to me{Enter}");
    const run = await engine.nextRun();
    engine.publishedFiles.set(ROCKET.id, { ...ROCKET, session_id: run.sessionId, reply_id: null });
    engine.publishedBytes.set(ROCKET.id, new TextEncoder().encode("bytes of rocket.png"));
    engine.publishedFiles.set(NOTES.id, { ...NOTES, session_id: run.sessionId, reply_id: 7 });
    engine.publishedBytes.set(NOTES.id, new TextEncoder().encode("bytes of notes.md"));

    await engineDoes(() => run.delta("Here's the zip."));
    await engineDoes(() => run.complete());

    await knownCard("notes.md");
    expect(within(sessionLog()).queryByRole("group", { name: "rocket.png" })).toBeNull();
  });
});
