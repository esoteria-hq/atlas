import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

export async function check({ page, verify, rpc, evidence }) {
  const button = (name) => page.getByRole("button", { name, exact: true });
  const save = (name, value) =>
    writeFileSync(join(evidence, name + ".json"), JSON.stringify(value, null, 2));

  verify("fixture", "cards");
  const trigger = { kind: "once", at: Math.floor(Date.now() / 1000) + 300 };
  const schedule = (name, instruction) =>
    rpc("routine.save", { name, instruction, trigger, enabled: true }).routine.id;
  const paused = schedule(
    "Market read",
    "Write one line on the sustainability software market each Monday",
  );
  const control = schedule("Renewals", "List the key accounts whose renewal falls this quarter");
  function read() {
    const { routines } = rpc("routine.list");
    return {
      paused: routines.find(({ id }) => id === paused),
      control: routines.find(({ id }) => id === control),
    };
  }
  async function waitForRoutine(description, ready) {
    const deadline = Date.now() + 30_000;
    while (!ready(read())) {
      if (Date.now() >= deadline) assert.fail(description);
      await delay(500);
    }
  }

  await page.reload();
  const rail = page.getByRole("navigation", { name: "Atlas" });
  await rail.getByRole("button", { name: "Routines", exact: true }).click();
  await page.getByRole("switch", { name: "Market read", checked: true }).click();
  await page.getByRole("switch", { name: "Market read", checked: false }).waitFor();
  await waitForRoutine("engine did not pause Market read", ({ paused }) => !paused.enabled);
  await page.screenshot({ path: join(evidence, "paused.png") });

  // Both are due in the same scheduler pass. The control rules out a stalled scheduler.
  verify("fixture", "clock", '{"minutes":6}');
  try {
    await waitForRoutine("control never ran", ({ control }) => control.runs.length > 0);
    verify("fixture", "settle");
    const result = read();
    save("scheduled", result);
    assert.deepEqual(result.control.runs.map((run) => run.status), ["completed"]);
    assert.equal(result.paused.enabled, false);
    assert.deepEqual(result.paused.runs, [], "paused routine ran");
  } finally {
    verify("fixture", "clock", '{"minutes":0}');
  }
  console.log("passed: paused routine skipped while the enabled routine ran");

  const event = () => JSON.parse(verify("fixture", "quiet"));
  const before = event();
  assert.equal(before.receipt.accepted, true);
  verify("fixture", "settle");
  await rail.getByRole("button", { name: /account and settings/i }).click();
  await page.getByRole("menuitem", { name: /Connectors/ }).click();
  await button("Manage Linear").click();
  await button("Disconnect").click();
  const confirm = page.getByRole("dialog", { name: "Disconnect Linear?" });
  await confirm.getByRole("button", { name: "Disconnect" }).click();
  await button("Undo disconnecting Linear").waitFor();
  await button("Connect Linear").waitFor({ timeout: 60_000 });
  await page.screenshot({ path: join(evidence, "disconnected.png") });
  const after = event();
  const providers = rpc("connection.list").connections.map(({ provider }) => provider);
  save("linear", { before, after, providers });
  assert(!providers.includes("linear"), "Linear still connected");
  assert.equal(after.status, 404, "signed event still reached the disconnected binding");
  console.log("passed: Linear accepted signed events only while connected");
}
