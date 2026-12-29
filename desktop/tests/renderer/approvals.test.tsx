// Approval cards in the chat: the email inside Atlas's reply, edited in place, then its settled
// line.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import type { FakeRun } from "./fake-run";
import { engineDoes, openSessionPage } from "./open-session";
import { cardOf } from "./open-main-window";

const EMAIL: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to priya@acme.com: Contract",
  heading: "Send Priya the contract",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "email.send",
    email: {
      to: ["priya@acme.com"],
      cc: ["raj@acme.com"],
      bcc: [],
      subject: "Contract",
      body: "Hi Priya,\n\nThursday works.",
      thread_id: null,
      attached: [{ name: "Acme proposal.pdf", size: 248_000, source: "file" }],
      replying_to: null,
    },
  },
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const INMAIL: ApprovalCard = {
  ...EMAIL,
  id: "card-4",
  kind: "browser.send",
  account: "www.linkedin.com",
  summary: "LinkedIn message to Priya Rao",
  heading: "LinkedIn message to Priya Rao",
  body: {
    kind: "browser.send",
    browser: {
      url: "https://www.linkedin.com/sales/inbox/compose",
      site: "LinkedIn",
      title: "Message Priya Rao",
      button: "Send",
      fields: [
        { label: "Subject", value: "Q3 numbers" },
        { label: "Message", value: "Hi Priya,\nthe numbers are in." },
      ],
    },
  },
};

const card = () =>
  screen.getByRole("region", { name: cardOf("Email to priya@acme.com: Contract") });

async function proposed(engine: FakeEngine, proposed: ApprovalCard = EMAIL) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Email Priya{Enter}");
  const run: FakeRun = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "DraftExternalMessage", {});
    run.toolComplete(
      "call-1",
      "DraftExternalMessage",
      true,
      "Proposed: waiting for the rep's approval.",
    );
    // A chat's card, as the engine places it (no Not now, and a chat card's keys).
    run.proposeCard("call-1", { ...proposed, place: "chat", session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return { ...opened, run };
}

describe("approval cards", () => {
  it("show the whole email Atlas wrote inside its reply", async () => {
    await proposed(new FakeEngine());

    const shown = card();
    expect(within(shown).getByRole("heading", { name: "Send Priya the contract" })).toBeVisible();
    expect(shown).not.toHaveTextContent("rowan@example.com");
    expect(shown).toHaveTextContent("To priya@acme.com");
    expect(shown).toHaveTextContent("Cc raj@acme.com");
    expect(shown).toHaveTextContent("Subject Contract");
    expect(within(shown).queryByRole("combobox")).toBeNull();
    expect(within(shown).queryByRole("textbox", { name: "Subject" })).toBeNull();
    expect(within(shown).getByRole("list", { name: "Attached" })).toHaveTextContent(
      "Acme proposal.pdf",
    );
    expect(within(shown).getByRole("textbox", { name: "Body" })).toHaveTextContent(
      "Thursday works.",
    );
    for (const name of [/^(Send|Book|Run)$/, "Discard"])
      expect(within(shown).getByRole("button", { name })).toBeEnabled();
    expect(within(shown).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("the email waits for Send on its inline card, says Sending… while it goes, then stays in the reply with a compact outcome", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    expect(engine.decisions).toMatchObject([]);
    const reply = card().closest("article[data-role='atlas']") as HTMLElement;
    expect(within(reply).getAllByRole("region")).toHaveLength(1);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(within(card()).queryByRole("button", { name: "Apply" })).not.toBeInTheDocument();
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-1", decision: "approve", by: "pressed" },
      ]),
    );
    expect(within(card()).queryByRole("button", { name: /^(Send|Book|Run)$/ })).toBeNull();
    expect(card()).toHaveTextContent("Sending…");
    await engineDoes(() => engine.settleCard("card-1", "sent"));
    expect(card()).not.toHaveTextContent(/Sending…|Sent\.|Done\./);
  });
  it("Ctrl+Enter in the body sends it as it stands", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("textbox", { name: "Body" }));
    await user.type(within(card()).getByRole("textbox", { name: "Body" }), " Signed.");
    await user.keyboard("{Control>}{Enter}{/Control}");

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          decision: "approve",
          edits: {
            body: `${EMAIL.body.kind === "email.send" ? EMAIL.body.email.body : ""} Signed.`,
          },
        },
      ]),
    );
  });

  it("names the account it goes from when the rep has more than one", async () => {
    await proposed(new FakeEngine(), { ...EMAIL, acts_from: "rowan@example.com" });

    expect(card()).toHaveTextContent("From rowan@example.com");
  });
  it("a send that failed with nothing gone stays in the reply as a stuck card: why, Try again, Discard", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: /^(Send|Book|Run)$/ }));

    await engineDoes(() =>
      engine.settleCard("card-1", "failed", "Google answered with an error (500)."),
    );

    expect(await within(card()).findByText("Google answered with an error (500).")).toBeVisible();
    expect(within(card()).getByText("Didn't send")).toBeVisible();
    expect(card()).toHaveTextContent(/^Email/);
    await user.click(within(card()).getByRole("button", { name: "Try again" }));
    await waitFor(() =>
      expect(engine.decisions.at(-1)).toMatchObject({
        approval_id: "card-1",
        decision: "try_again",
        by: "pressed",
      }),
    );
    await engineDoes(() => engine.settleCard("card-1", "failed", "Google still says no."));
    await user.click(await within(card()).findByRole("button", { name: "Discard" }));
    await waitFor(() =>
      expect(within(card()).queryByRole("button", { name: "Try again" })).toBeNull(),
    );
    expect(engine.decisions.at(-1)?.decision).toBe("dismiss");
  });

  it("a send Atlas couldn't confirm says so and leaves nothing to press", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: /^(Send|Book|Run)$/ }));

    await engineDoes(() =>
      engine.settleCard(
        "card-1",
        "unknown",
        "Atlas can't tell whether it went: check your Sent folder.",
      ),
    );

    expect(card()).toHaveTextContent("Atlas can't tell whether it went: check your Sent folder.");
    expect(
      within(card())
        .queryAllByRole("button")
        .map((button) => button.getAttribute("aria-label")),
    ).toEqual(["Open Acme proposal.pdf"]);
  });

  it("a decision the engine refuses says why, and the card can be decided again", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    engine.decisionRefusal = "Atlas isn't connected right now.";

    await user.click(within(card()).getByRole("button", { name: /^(Send|Book|Run)$/ }));

    await waitFor(() =>
      expect(within(card()).getByRole("alert")).toHaveTextContent(
        "Atlas couldn't do that. Atlas isn't connected right now.",
      ),
    );
    expect(within(card()).getByRole("button", { name: /^(Send|Book|Run)$/ })).toBeEnabled();
  });

  it("a card decided on another computer changes here too", async () => {
    const engine = new FakeEngine();
    await proposed(engine);

    await engineDoes(() => engine.settleCard("card-1", "dismissed"));

    expect(within(card()).queryByRole("button", { name: /^(Send|Book|Run)$/ })).toBeNull();
    expect(card()).not.toHaveTextContent("Dismissed.");
    expect(within(card()).getByRole("status")).toHaveTextContent(`Withdrawn${EMAIL.summary}`);
  });
});

describe("a send on a website", () => {
  const inmail = () =>
    screen.getByRole("region", { name: cardOf("LinkedIn message to Priya Rao") });
  it("shows its words, the button and the picture Atlas took, the page named once by its title", async () => {
    const engine = new FakeEngine();
    engine.pictures.set("card-4", "cGljdHVyZQ==");
    await proposed(engine, INMAIL);

    const shown = inmail();
    expect(shown).not.toHaveTextContent("Page Message Priya Rao");
    expect(within(shown).getByRole("button", { name: "Send" })).toBeInTheDocument();
    expect(shown).toHaveTextContent("Subject Q3 numbers");
    expect(within(shown).getByText(/the numbers are in\./)).toBeInTheDocument();
    const picture = await within(shown).findByRole("img", { name: "The page Atlas filled" });
    expect(picture).toHaveAttribute("src", "data:image/jpeg;base64,cGljdHVyZQ==");
    expect(within(shown).getByRole("button", { name: /^(Send|Book|Run)$/ })).toBeEnabled();
    expect(within(shown).getByRole("button", { name: "Discard" })).toBeEnabled();
  });
  it("Send it myself sets the card aside and opens the Screen with the rep in control", async () => {
    const engine = new FakeEngine();
    const { user, run } = await proposed(engine, INMAIL);

    await user.click(within(inmail()).getByRole("button", { name: "Send it myself" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-4", decision: "do_it_myself", by: "pressed" },
      ]),
    );
    await waitFor(() =>
      expect(within(inmail()).queryByRole("button", { name: "Send it myself" })).toBeNull(),
    );
    expect(inmail()).not.toHaveTextContent("You're sending it yourself");
    expect(screen.getByRole("complementary", { name: "Cloud computer" })).toBeInTheDocument();
    await waitFor(() =>
      expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]),
    );
  });
});
