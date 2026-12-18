// Unit tests for SignalDiffView and optional signal_context rendering in EmailShown.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { ApprovalCard, EmailDraft } from "../../src/contract/generated";
import { createEngineClient } from "../../src/renderer/api";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { EmailShown } from "../../src/renderer/app/approvals/EmailCard";
import { SignalDiffView } from "../../src/renderer/app/approvals/SignalDiffView";
import { ChatContext, type ChatStores } from "../../src/renderer/app/session/chat-context";
import { createChat } from "../../src/renderer/store/chat";
import { createMadeFiles } from "../../src/renderer/store/made-files";
import { createSessionList } from "../../src/renderer/store/sessions";
import { createUnsent } from "../../src/renderer/store/unsent";
import { webBridge } from "../../web/bridge";

const BASE_EMAIL: EmailDraft = {
  to: ["priya@northstar.io"],
  cc: [],
  bcc: [],
  subject: "Scaling your outbound after Series B",
  body: "Hi Priya,\n\nSaw the $18M Series B (Q2) announcement and your notes on migrating off HubSpot.\n\nWorth 15 minutes Thursday?",
  thread_id: null,
  signature: "Rowan Park\nVP Sales",
  footer: "Northstar Outreach · Reply stop to opt out",
};

const SIGNAL_EMAIL: EmailDraft = {
  ...BASE_EMAIL,
  signal_context: {
    provenance_chain: ["Signal: Clay + Call", "Drafted email", "Needs your yes"],
    injected_signals: [
      {
        chip_label: "Funding round",
        span_text: "$18m series b (q2)",
        source_connector: "Clay",
      },
      {
        chip_label: "CRM migration",
        span_text: "migrating off HubSpot",
        source_connector: "Call notes",
      },
    ],
    generic_template:
      "Hi Priya,\n\nJust checking in to see if you have 15 minutes this week to discuss our platform.",
  },
};

function makeCard(email: EmailDraft): ApprovalCard {
  return {
    id: "card-sales-1",
    session_id: "session-sales-1",
    kind: "email.send",
    account: "rowan@acme.com",
    summary: "Email to priya@northstar.io: Scaling your outbound",
    heading: "Send signal-grounded outreach to Priya",
    status: "pending",
    lifecycle: { status: "pending" },
    edited: false,
    body: {
      kind: "email.send",
      email,
    },
    proposed_at: 1_791_558_000,
    click_only: false,
    yes_word: "Send",
    place: "approvals",
    category: "grow",
  };
}

describe("SignalDiffView", () => {
  it("returns null when email has no signal_context", () => {
    const { container } = render(<SignalDiffView email={BASE_EMAIL} />);
    expect(container.firstChild).toBeNull();
  });

  it("renders provenance chain, clickable signal chips, strikethrough generic template, and inline highlighted spans", () => {
    const { container } = render(<SignalDiffView email={SIGNAL_EMAIL} />);

    expect(container.querySelector("[data-signal-diff]")).not.toBeNull();

    const provenanceList = screen.getByRole("list", { name: "Provenance chain" });
    const steps = within(provenanceList).getAllByRole("listitem");
    expect(steps).toHaveLength(3);
    expect(steps[0]).toHaveTextContent("Signal: Clay + Call");
    expect(steps[1]).toHaveTextContent("->Drafted email");
    expect(steps[2]).toHaveTextContent("->Needs your yes");

    const chipsGroup = screen.getByRole("group", { name: "Signal sources" });
    const chipButtons = within(chipsGroup).getAllByRole("button");
    expect(chipButtons).toHaveLength(2);
    expect(chipButtons[0]).toHaveAttribute("aria-pressed", "false");
    expect(chipButtons[0]).toHaveTextContent("Funding round");
    expect(chipButtons[0]).toHaveTextContent("Clay");
    expect(chipButtons[1]).toHaveAttribute("aria-pressed", "false");
    expect(chipButtons[1]).toHaveTextContent("CRM migration");
    expect(chipButtons[1]).toHaveTextContent("Call notes");

    const genericSection = screen.getByRole("region", { name: "Generic template" });
    expect(within(genericSection).getByText("Generic template")).toBeVisible();
    expect(within(genericSection).getByText("Skipped")).toBeVisible();
    const genericCopy = within(genericSection).getByText(/Just checking in/);
    expect(genericCopy.parentElement).toHaveClass("line-through");

    const groundedSection = screen.getByRole("region", { name: "Signal-grounded draft" });
    expect(within(groundedSection).getByText("Signal-grounded draft")).toBeVisible();
    expect(within(groundedSection).getByText("Verified sources")).toBeVisible();

    const marks = groundedSection.querySelectorAll("mark[data-signal-span]");
    expect(marks).toHaveLength(2);
    // Preserves original casing from email body even when span_text differs in case
    // and has regex chars.
    expect(marks[0]).toHaveTextContent("$18M Series B (Q2)");
    expect(marks[1]).toHaveTextContent("migrating off HubSpot");
    expect(marks[0]).not.toHaveAttribute("data-signal-lit", "true");
    expect(marks[1]).not.toHaveAttribute("data-signal-lit", "true");

    expect(within(groundedSection).getByLabelText("Your signature")).toHaveTextContent(
      "Rowan Park",
    );
    expect(within(groundedSection).getByLabelText("Every email ends with")).toHaveTextContent(
      "Reply stop to opt out",
    );
  });

  it("toggles aria-pressed and data-signal-lit on the matching span when clicking a signal chip", () => {
    render(<SignalDiffView email={SIGNAL_EMAIL} />);

    const fundingChip = screen.getByRole("button", { name: /Funding round/ });
    const migrationChip = screen.getByRole("button", { name: /CRM migration/ });
    const groundedSection = screen.getByRole("region", { name: "Signal-grounded draft" });
    const marks = groundedSection.querySelectorAll("mark[data-signal-span]");

    fireEvent.click(fundingChip);
    expect(fundingChip).toHaveAttribute("aria-pressed", "true");
    expect(migrationChip).toHaveAttribute("aria-pressed", "false");
    expect(marks[0]).toHaveAttribute("data-signal-lit", "true");
    expect(marks[1]).not.toHaveAttribute("data-signal-lit", "true");

    fireEvent.click(migrationChip);
    expect(fundingChip).toHaveAttribute("aria-pressed", "false");
    expect(migrationChip).toHaveAttribute("aria-pressed", "true");
    expect(marks[0]).not.toHaveAttribute("data-signal-lit", "true");
    expect(marks[1]).toHaveAttribute("data-signal-lit", "true");

    // Clicking the active chip again clears active highlight focus.
    fireEvent.click(migrationChip);
    expect(migrationChip).toHaveAttribute("aria-pressed", "false");
    expect(marks[1]).not.toHaveAttribute("data-signal-lit", "true");
  });

  it("renders single-column highlighted draft with signature and footer when generic_template is absent", () => {
    const noGenericEmail: EmailDraft = {
      ...BASE_EMAIL,
      signal_context: {
        provenance_chain: ["Signal: Call notes", "Drafted email"],
        injected_signals: [{ chip_label: "CRM migration", span_text: "migrating off HubSpot" }],
        generic_template: null,
      },
    };

    const { container } = render(<SignalDiffView email={noGenericEmail} />);

    expect(screen.queryByRole("region", { name: "Generic template" })).toBeNull();
    expect(container.querySelector("[data-signal-comparison]")).toBeNull();

    const groundedSection = screen.getByRole("region", { name: "Signal-grounded draft" });
    const marks = groundedSection.querySelectorAll("mark[data-signal-span]");
    expect(marks).toHaveLength(1);
    expect(marks[0]).toHaveTextContent("migrating off HubSpot");
    expect(within(groundedSection).getByLabelText("Your signature")).toBeVisible();
    expect(within(groundedSection).getByLabelText("Every email ends with")).toBeVisible();
  });
});

describe("EmailShown with optional signal_context", () => {
  const off = { takenOff: [] as readonly number[], takeOff: null };
  let previousBridge: typeof window.atlas;

  beforeEach(() => {
    previousBridge = window.atlas;
    window.atlas = webBridge();
  });

  afterEach(() => {
    window.atlas = previousBridge;
  });

  function renderEmailShown(email: EmailDraft) {
    const engine = createEngineClient();
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const chatStores: ChatStores = {
      chat: createChat(engine),
      sessions: createSessionList(engine),
      unsent: createUnsent(),
      madeFiles: createMadeFiles(),
    };
    return render(
      <QueryClientProvider client={queries}>
        <EngineContext value={engine}>
          <ChatContext value={chatStores}>
            <EmailShown card={makeCard(email)} email={email} off={off} />
          </ChatContext>
        </EngineContext>
      </QueryClientProvider>,
    );
  }

  it("renders SignalDiffView inside Body when signal_context is present", () => {
    const { container } = renderEmailShown(SIGNAL_EMAIL);

    const bodyField = container.querySelector('[data-field="Body"]');
    expect(bodyField).not.toBeNull();
    expect(bodyField?.querySelector("[data-signal-diff]")).not.toBeNull();
    expect(bodyField?.querySelectorAll("mark[data-signal-span]")).toHaveLength(2);
    expect(screen.getByText("Generic template")).toBeVisible();
    expect(screen.getByText("Signal-grounded draft")).toBeVisible();
  });

  it("keeps standard plain EmailWords rendering when signal_context is absent", () => {
    const { container } = renderEmailShown(BASE_EMAIL);

    const bodyField = container.querySelector('[data-field="Body"]');
    expect(bodyField).not.toBeNull();
    expect(bodyField?.querySelector("[data-signal-diff]")).toBeNull();
    expect(bodyField?.querySelector(".letter")).not.toBeNull();
    expect(bodyField).toHaveTextContent("Saw the $18M Series B (Q2) announcement");
  });
});
