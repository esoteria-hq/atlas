// Words Atlas wrote and then gave up (its reply stopped at the output limit and was asked again)
// come off the reply as the engine takes them back, so the words that replace them stand alone.
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineDoes, messageBox, openSessionPage, said } from "./open-session";

async function asked(engine: FakeEngine) {
  const { user } = await openSessionPage(engine);
  await user.type(messageBox(), "When does Acme renew?{Enter}");
  return engine.nextRun();
}

describe("words taken back", () => {
  it("the words a given-up call wrote leave the reply before the words written again", async () => {
    const engine = new FakeEngine();
    const run = await asked(engine);

    await engineDoes(() => run.delta("Acme renews in"));
    await engineDoes(() => run.retract("Acme renews in"));
    await engineDoes(() => run.delta("Acme renews in March."));

    expect(said().at(-1)).toBe("atlasAcme renews in March.");
  });

  it("only the words since the last step are taken back", async () => {
    const engine = new FakeEngine();
    const run = await asked(engine);

    await engineDoes(() => run.delta("Checking the CRM."));
    await engineDoes(() => run.toolStart("call-1", "crm_lookup"));
    await engineDoes(() => run.toolComplete("call-1", "crm_lookup", true, "Found Acme"));
    await engineDoes(() => run.delta("Acme renews in"));
    await engineDoes(() => run.retract("Acme renews in"));
    await engineDoes(() => run.delta("March."));

    const reply = said().at(-1) ?? "";
    expect(reply).toContain("Checking the CRM.");
    expect(reply).toMatch(/March\.$/);
    expect(reply).not.toContain("Acme renews in");
  });
});
