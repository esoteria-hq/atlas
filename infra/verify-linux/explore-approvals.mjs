import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";

export async function check({ page, verify, rpc, evidence }) {
  const button = (parent, name) => parent.getByRole("button", { name, exact: true });
  const draft = "Email customer@example.test";
  const reply = "Reply to Customer";
  const edit = "Approved after review.";

  function propose(scenario) {
    verify("fixture", scenario);
    verify("fixture", "settle");
  }

  async function open(heading) {
    const card = page.getByRole("region", { name: heading, exact: true });
    const row = button(page, `${heading}, needs your yes`);
    await card.or(row).waitFor();
    if (!(await card.isVisible())) await row.click();
    return card;
  }

  async function receipt(heading, status) {
    const item = page.getByRole("listitem", { name: heading, exact: true });
    await item.getByRole("status").filter({ hasText: status }).waitFor();
    verify("fixture", "settle");
    const { cards } = rpc("approval.list", { include_recent: true });
    assert.deepEqual(
      cards.filter((card) => card.heading === heading).map((card) => card.status),
      [status.toLowerCase()],
      heading,
    );
  }

  propose("own-send");
  await page.getByRole("navigation", { name: "Atlas" }).getByRole("button", { name: /^Needs you/ }).click();
  const email = await open(draft);
  const body = email.getByRole("textbox", { name: "Body" });
  await body.click();
  await body.fill(edit);
  await body.press("Tab");
  const send = button(email, "Send");
  const undo = button(email, "Undo");
  await send.dblclick();
  await undo.waitFor();
  await page.screenshot({ path: join(evidence, "approvals/undo.png") });
  await undo.click();
  await send.waitFor();
  const { cards } = rpc("approval.list", { include_recent: true });
  assert.equal(cards.find((card) => card.heading === draft)?.status, "pending", "Undo kept the draft");

  await send.dblclick();
  await receipt(draft, "Sent");

  propose("own-reply");
  await button(await open(reply), "Discard").click();
  await receipt(reply, "Dismissed");
  verify("snapshot", "approvals/receipts");
  verify("fixture", "evidence", "approvals/provider");
  const provider = JSON.parse(readFileSync(join(evidence, "approvals/provider.json"), "utf8"));
  assert.equal(provider.gmail_sends.length, 1, "Gmail send requests after double Send and Discard");
  assert.deepEqual(provider.sent_messages.map(({ to, subject, body }) => [to, subject, body.trimEnd()]), [
    ["customer@example.test", "Pilot proposal timing", edit],
  ]);
  console.log("approvals: double Send delivered the edit once, Discard sent nothing");
}
