import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { join } from "node:path";

// A check only after each click would miss a previous conversation painted during the switch.
function watchSwitches() {
  const seen = [];
  const mixed = [];
  let frame;
  function sample() {
    const title = document.querySelector("main h1")?.textContent;
    const words = document.querySelector('main [role="log"]')?.innerText ?? "";
    for (const id of ["01", "02"]) {
      if (!words.includes(`request ${id}`)) continue;
      if (title !== `Finished chat ${id}`) mixed.push({ title, words });
      else if (seen.at(-1) !== id) seen.push(id);
    }
    frame = requestAnimationFrame(sample);
  }
  sample();
  return () => {
    cancelAnimationFrame(frame);
    return { seen, mixed };
  };
}

export async function check({ page, state, rpc, evidence }) {
  execFileSync("uv", ["run", "python", ".claude/skills/verify-atlas/seed-finished-chats.py", "2"], {
    env: { ...process.env, ATLAS_HOME: state.home },
  });
  const sessions = () => rpc("session.list").sessions;
  const before = sessions();
  const [kept, deleted] = ["01", "02"].map((id) =>
    before.find((chat) => chat.title === `Finished chat ${id}`),
  );
  assert.ok(kept && deleted, "Both seeded chats must exist before switching");
  const rail = page.getByRole("group", { name: "Chats", exact: true });
  const row = (chat) => rail.getByRole("button", { name: chat.title, exact: true });
  const messages = page.getByRole("log", { name: "Messages" });
  const composer = page.getByRole("textbox", { name: "Message Atlas", exact: true });
  const draft = "Keep this unsent in chat 01";
  const open = async (chat) => {
    await row(chat).click();
    await page.getByRole("heading", { name: chat.title, exact: true }).waitFor();
    await messages.getByText(chat.preview, { exact: true }).waitFor();
    await messages.getByText(`Here is the summary for request ${chat.title.slice(-2)}.`).waitFor();
  };

  await page.reload();
  await open(kept);
  await composer.fill(draft);
  const monitor = await page.evaluateHandle(watchSwitches);
  await open(deleted);
  assert.equal(await composer.inputValue(), "", "Draft leaked to the other chat");
  for (let turn = 0; turn < 3; turn++) {
    await row(kept).click();
    await row(deleted).click();
  }
  await open(kept);
  assert.equal(await composer.inputValue(), draft);
  const switches = await monitor.evaluate((stop) => stop());
  writeFileSync(join(evidence, "chat-switches.json"), JSON.stringify(switches));
  assert.deepEqual(switches.mixed, [], "Messages appeared under the wrong chat heading");
  assert.ok(switches.seen.includes("01") && switches.seen.includes("02"), "Missed a chat");
  console.log("coverage: chat messages and unsent drafts stayed separate across eight switches");

  await page.reload();
  await open(kept);
  assert.equal(await composer.inputValue(), draft, "Unsent chat draft lost on reload");
  await page.screenshot({ path: join(evidence, "chat-draft.png") });
  console.log("coverage: unsent chat draft survived reload");

  await row(deleted).click({ button: "right" });
  await page.getByRole("menuitem", { name: "Delete", exact: true }).click();
  await page.getByRole("button", { name: "Delete chat", exact: true }).click();
  await page.getByText("Chat deleted.", { exact: true }).waitFor();
  await page.reload();
  await open(kept);
  assert.equal(await row(deleted).count(), 0, "Deleted chat returned to the rail");
  const after = sessions();
  writeFileSync(join(evidence, "chat-deletion.json"), JSON.stringify({ before, after }, null, 2));
  assert.ok(after.some((chat) => chat.id === kept.id), "Unrelated chat deleted");
  assert.ok(!after.some((chat) => chat.id === deleted.id), "Deleted chat returned from the engine");
  await page.screenshot({ path: join(evidence, "chat-deleted.png") });
  console.log("coverage: deleted chat stayed gone after reload in the rail and session.list");
}
