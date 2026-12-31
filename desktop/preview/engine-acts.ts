// What the preview's fake engine does on its own, where a test would drive it: a chat gets a canned
// answer streamed back, an approved card goes out a moment later with what each kind says once
// done, and a website card has a picture of its page.
import type { ApprovalCard } from "../src/contract/generated";
import type { FakeEngine } from "../tests/renderer/fake-engine";

const ANSWER =
  "(Preview) This is the fake engine: there's no model behind it. In the real app Atlas answers " +
  "here, and anything it would send waits for your yes.";

/** Answers every message sent in chat, word by word, so a chat never hangs on the fake. */
async function answerChats(engine: FakeEngine): Promise<never> {
  for (;;) {
    const run = await engine.nextRun();
    for (const word of ANSWER.split(/(?<= )/)) {
      run.delta(word);
      await new Promise((resolve) => setTimeout(resolve, 30));
    }
    run.complete();
  }
}

/** The card done, as the engine says once it went. */
function goOut(engine: FakeEngine, card: ApprovalCard): void {
  const { body } = card;
  if (body.kind === "finance.buy")
    return engine.movePurchase(card.id, "sent", {
      status: "Paid",
      outcome: "SaaStr confirmed the order.",
      confirmation: "Order SA-27-0412: 1 x SaaStr Annual 2027 ticket.",
    });
  if (body.kind === "finance.write")
    return engine.settleFinance(card.id, "sent", `${body.finance.app} made the change.`);
  if (body.kind === "instantly.send")
    return engine.settleCampaign(
      card.id,
      "sent",
      `Sending: “${body.campaign.campaign}” is active.`,
    );
  if (body.kind === "credits.spend") {
    const said = `Looked up ${body.spend.count} people: found ${body.spend.count - 4} emails.`;
    return engine.settleSpend(card.id, "sent", {
      said,
      credits_spent: body.spend.count - 4,
      balance: (body.spend.balance ?? 0) - (body.spend.count - 4),
    });
  }
  if (body.kind === "credits.app_action")
    return engine.settleAppAction(card.id, "sent", {
      said: `Ran ${body.app_action.action} in ${body.app_action.app}: 1 credit spent.`,
      answer: '{ "email": "anna.weber@fourthcoffee.com", "score": 94 }',
      credits_spent: 1,
      balance: (body.app_action.balance ?? 1) - 1,
    });
  if (body.kind === "app.launch")
    return engine.settleAppLaunch(card.id, "sent", {
      said: `Ran ${body.app_launch.action} in ${body.app_launch.app}.`,
      answer: '{ "status": "active" }',
    });
  const link =
    body.kind === "slack.send" ? "https://northwind.slack.com/archives/C0DEALS/p1791558000" : null;
  engine.settleCard(card.id, "sent", null, link);
}

/** An approved card goes out after a moment, as the real engine reports it. */
function sendApproved(engine: FakeEngine): void {
  const decide = engine.handlers["approval.decide"];
  engine.handlers["approval.decide"] = (params, exchange) => {
    decide(params, exchange);
    if (params.decision !== "approve") return;
    setTimeout(() => {
      const card = engine.cards.get(params.approval_id);
      if (card?.status === "sending") goOut(engine, card);
    }, 1500);
  };
}

/** A picture of the page a website card would press Send on, drawn as its fields stand. */
function pagePicture(card: ApprovalCard): string | null {
  const canvas = document.createElement("canvas");
  const pen = canvas.getContext("2d");
  if (!pen || card.body.kind !== "browser.send") return null;
  const { browser } = card.body;
  canvas.width = 640;
  canvas.height = 360;
  pen.fillStyle = "#f3f2ef";
  pen.fillRect(0, 0, 640, 360);
  pen.fillStyle = "#ffffff";
  pen.fillRect(40, 30, 560, 300);
  pen.fillStyle = "#1d1d1f";
  pen.font = "600 18px system-ui";
  pen.fillText(browser.title, 64, 70);
  pen.font = "14px system-ui";
  browser.fields.forEach((field, i) => {
    const top = 100 + i * 80;
    pen.fillStyle = "#666666";
    pen.fillText(field.label, 64, top);
    pen.strokeStyle = "#c8c8c8";
    pen.strokeRect(64, top + 8, 512, 48);
    pen.fillStyle = "#1d1d1f";
    pen.fillText(field.value.split("\n")[0] ?? "", 76, top + 38);
  });
  pen.fillStyle = "#0a66c2";
  pen.fillRect(496, 282, 80, 32);
  pen.fillStyle = "#ffffff";
  pen.fillText(browser.button, 516, 303);
  return canvas.toDataURL("image/jpeg", 0.85).split(",")[1] ?? null;
}

/** An answer to a question Atlas's own work asked, which has no chat in this world: the work goes
 * on and needs the user no more. */
function takeAnswers(engine: FakeEngine): void {
  const answer = engine.handlers["task.answer"];
  engine.handlers["task.answer"] = (params, exchange) => {
    const task = engine.tasks.get(params.task_id);
    const work = [...engine.executions.values()].find((card) => card.task.id === params.task_id);
    if (!task || !work?.needs_you) return answer(params, exchange);
    const now = Date.now() / 1000;
    Object.assign(task, { status: "running", wait_reason: null, updated_at: now });
    Object.assign(work, { task, needs_you: false });
    exchange.answer({ accepted: true });
  };
}

/** Sets the fake engine acting on its own, as the real one would. */
export function actLikeTheEngine(engine: FakeEngine): void {
  void answerChats(engine);
  sendApproved(engine);
  takeAnswers(engine);
  for (const card of engine.cards.values()) {
    const picture = card.body.kind === "browser.send" ? pagePicture(card) : null;
    if (picture) engine.pictures.set(card.id, picture);
  }
}
