// Email draft card upgrades: Gmail Remove/Restore signature toggle and clickable reply deep-link.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, EmailDraft, EmailReplyingTo } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import type { FakeRun } from "./fake-run";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";

const REPLYING: EmailReplyingTo = {
  sender: "Priya Shah <priya@acme.com>",
  date: "Mon, 13 Oct 2026 15:02:00 -0700",
  subject: "Pilot",
  preview: "Could you send the updated numbers?",
};

const BASE_DRAFT: EmailDraft = {
  to: ["priya@acme.com"],
  cc: [],
  bcc: [],
  subject: "Re: Pilot",
  body: "Hi Priya,\n\nHere are the updated numbers.",
  thread_id: "thread-42",
  mailbox: "Gmail",
  signature: "Rowan Holland\nFounder, Esoteria",
  replying_to: REPLYING,
  reply_link: "https://mail.google.com/mail/?authuser=rowan%40example.com#all/thread-42",
};

const BASE_CARD: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to priya@acme.com: Re: Pilot",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: { kind: "email.send", email: BASE_DRAFT },
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const card = () => screen.getByRole("region", { name: "Email to priya@acme.com: Re: Pilot" });

async function propose(engine: FakeEngine, cardData: ApprovalCard = BASE_CARD) {
  const opened = await openMainWindow({ engine });
  await opened.user.type(messageBox(), "Reply to Priya{Enter}");
  const run: FakeRun = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "SendEmail", {});
    run.toolComplete("call-1", "SendEmail", true, "Proposed.");
    run.proposeCard("call-1", { ...cardData, id: "card-1", session_id: run.sessionId });
    run.complete("Waiting for your approval.");
  });
  return opened;
}

describe("email draft card signature toggle and reply deep-link", () => {
  it("toggles Remove signature and Restore signature, sending remove_signature in edits", async () => {
    const engine = new FakeEngine();
    const { user } = await propose(engine);

    const shown = card();
    expect(within(shown).getByLabelText("Your signature")).toHaveTextContent(
      "Rowan Holland Founder, Esoteria",
    );

    await user.click(within(shown).getByRole("button", { name: "Remove signature" }));
    expect(within(shown).queryByLabelText("Your signature")).toBeNull();
    expect(shown).toHaveTextContent("Signature removed");
    expect(within(shown).getByRole("button", { name: "Restore signature" })).toBeVisible();

    await user.click(within(shown).getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(engine.decisions).toContainEqual(
        expect.objectContaining({
          approval_id: "card-1",
          decision: "approve",
          edits: { remove_signature: true },
        }),
      ),
    );
  });

  it("restoring the signature returns the preview and omits remove_signature on send", async () => {
    const engine = new FakeEngine();
    const { user } = await propose(engine);

    const shown = card();
    await user.click(within(shown).getByRole("button", { name: "Remove signature" }));
    await user.click(within(shown).getByRole("button", { name: "Restore signature" }));

    expect(within(shown).getByLabelText("Your signature")).toHaveTextContent("Rowan Holland");
    expect(within(shown).getByRole("button", { name: "Remove signature" })).toBeVisible();

    await user.click(within(shown).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(engine.decisions[0]?.edits).toBeUndefined();
  });

  it("omits the Remove signature toggle when there is no signature", async () => {
    await propose(new FakeEngine(), {
      ...BASE_CARD,
      body: { kind: "email.send", email: { ...BASE_DRAFT, signature: "" } },
    });

    const shown = card();
    expect(within(shown).queryByRole("button", { name: "Remove signature" })).toBeNull();
  });

  it("renders a clickable external reply link inside Replying to and standalone In reply to", async () => {
    await propose(new FakeEngine());

    const replying = within(card()).getByRole("region", { name: "Replying to" });
    const link = within(replying).getByRole("link", { name: "Open in Gmail" });
    expect(link).toHaveAttribute(
      "href",
      "https://mail.google.com/mail/?authuser=rowan%40example.com#all/thread-42",
    );
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("renders standalone In reply to link when replying_to metadata is absent and drops unsafe URLs", async () => {
    await propose(new FakeEngine(), {
      ...BASE_CARD,
      body: {
        kind: "email.send",
        email: {
          ...BASE_DRAFT,
          mailbox: "Outlook",
          replying_to: null,
          reply_link: "https://outlook.office.com/mail/deeplink/read/AAMk123",
        },
      },
    });

    const region = within(card()).getByRole("region", { name: "In reply to" });
    const link = within(region).getByRole("link", { name: "Open in Outlook" });
    expect(link).toHaveAttribute("href", "https://outlook.office.com/mail/deeplink/read/AAMk123");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("ignores unsafe reply_link protocols and hides removed signatures on settled cards", async () => {
    await propose(new FakeEngine(), {
      ...BASE_CARD,
      status: "sent",
      lifecycle: { status: "sent" },
      body: {
        kind: "email.send",
        email: {
          ...BASE_DRAFT,
          replying_to: null,
          reply_link: "javascript:alert(1)",
          signature_removed: true,
        },
      },
    });

    const shown = card();
    expect(within(shown).queryByRole("region", { name: "In reply to" })).toBeNull();
    expect(within(shown).queryByLabelText("Your signature")).toBeNull();
  });
});
