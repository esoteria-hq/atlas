// Integration tests for @ mentions and Quote-Reply inside SessionPage and Composer.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { dayKeyOf } from "../../src/renderer/lib/time";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

function seedIntegrationData(engine: FakeEngine) {
  engine.providers = ["google"];
  engine.connect("hannah@northwind.io");
  engine.skills.entries = [engineSkill("secret-outreach-skill")];
  engine.homeProjects.push("project-top-secret");

  engine.handlers["mcp.catalog"] = (_params, { answer }) =>
    answer({
      presets: [
        {
          id: "linear-mcp",
          service_id: "linear",
          name: "Linear",
          url: "https://mcp.linear.app",
          auth: "oauth",
          category: "engineering",
          business: "engineering",
          about: "Issues and cycles",
          advertised_scopes: [],
          offered: true,
          problem: null,
          checks_meeting_notes: false,
        },
      ],
    });

  engine.rolodexPages.add(
    pageOf(
      entryOf({
        path: "people/hannah-kowalski.md",
        name: "Hannah Kowalski",
        title: "VP Sales",
        company_name: "Northwind",
        emails: ["hannah@northwind.io"],
      }),
    ),
  );
  engine.rolodexPages.add(
    pageOf(
      entryOf({
        path: "companies/northwind.md",
        name: "Northwind",
        kind: "company",
      }),
    ),
  );

  engine.documents.set("brief-1", {
    id: "brief-1",
    kind: "morning",
    title: "Friday Brief",
    for_date: dayKeyOf(new Date()),
    created_at: Date.now() / 1000,
    task_id: "task-1",
    body: "Account summary",
  });
}

afterEach(() => {
  window.getSelection()?.removeAllRanges();
  vi.restoreAllMocks();
});

describe("SessionPage composer @ mentions and Quote-Reply", () => {
  it("opens @ mentions across Apps, Rolodex, and Docs, inserts via keyboard without submitting, and handles Escape while working", async () => {
    const engine = new FakeEngine();
    seedIntegrationData(engine);
    engine.seed(
      "northwind",
      [
        ["rep", "How is Northwind looking?"],
        ["atlas", "Northwind renews on May 14 with 140 seats."],
      ],
      "Northwind",
    );

    const { user, messageBox } = await openSessionPage(engine);
    await openFromRail("Northwind");
    await waitFor(() => expect(messageBox()).toHaveAccessibleName("Message Atlas"));

    await user.type(messageBox(), "Check @");
    const listbox = await screen.findByRole("listbox", { name: "Mention suggestions" });
    expect(within(listbox).getByRole("option", { name: /Google/i })).toBeInTheDocument();
    expect(within(listbox).getByRole("option", { name: /Hannah Kowalski/i })).toBeInTheDocument();
    expect(within(listbox).getByRole("option", { name: /Friday Brief/i })).toBeInTheDocument();
    expect(within(listbox).queryByText(/secret-outreach-skill/i)).not.toBeInTheDocument();
    expect(within(listbox).queryByText(/project-top-secret/i)).not.toBeInTheDocument();

    // Pressing ArrowDown then Enter selects the second option without submitting the message.
    const secondLabel = within(listbox)
      .getAllByRole("option")[1]
      ?.querySelector(".font-medium")?.textContent;
    if (!secondLabel) throw new Error("expected second mention option");
    await user.keyboard("{ArrowDown}{Enter}");

    expect(screen.queryByRole("listbox", { name: "Mention suggestions" })).not.toBeInTheDocument();
    expect(messageBox()).toHaveValue(`Check @${secondLabel} `);
    expect(engine.requests.filter((r) => r.method === "prompt.submit")).toHaveLength(0);

    // Continuing to type after insertion keeps the menu closed; typing another @ re-opens it.
    await user.type(messageBox(), "and @lin");
    const linearListbox = await screen.findByRole("listbox", { name: "Mention suggestions" });
    expect(within(linearListbox).getByRole("option", { name: /Linear/i })).toBeInTheDocument();
    await user.keyboard("{Enter}");
    expect(messageBox()).toHaveValue(`Check @${secondLabel} and @Linear `);
    await user.keyboard("{Enter}");

    // While Atlas works, opening @ and pressing Escape dismisses the menu without stopping.
    const run = await engine.nextRun();
    expect(run.prompt).toBe(`Check @${secondLabel} and @Linear`);

    await user.type(messageBox(), "Also check @han");
    await screen.findByRole("listbox", { name: "Mention suggestions" });
    await user.keyboard("{Escape}");

    expect(screen.queryByRole("listbox", { name: "Mention suggestions" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
    await user.clear(messageBox());
    expect(screen.getByRole("button", { name: "Stop" })).toBeEnabled();

    await engineDoes(() => run.complete("Shared with Claire Bennett."));
  });

  it("supports Reply button, QuoteChip clear/jump, SelectionQuoteBar Cmd/Ctrl+L, and Bubble quote preview", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "northwind",
      [
        ["rep", "How is Northwind looking?"],
        ["atlas", "Northwind renews on May 14 with 140 seats and annual billing."],
      ],
      "Northwind",
    );

    const { user, messageBox } = await openSessionPage(engine);
    await openFromRail("Northwind");
    await waitFor(() =>
      expect(
        within(sessionLog()).getByText(
          "Northwind renews on May 14 with 140 seats and annual billing.",
        ),
      ).toBeVisible(),
    );

    const atlasArticle = within(sessionLog())
      .getByText("Northwind renews on May 14 with 140 seats and annual billing.")
      .closest<HTMLElement>('article[data-role="atlas"]');
    if (!atlasArticle) throw new Error("expected atlas article");

    // 1. Click Reply on Atlas's answer to open QuoteChip and clear it with Remove quote.
    await user.click(within(atlasArticle).getByRole("button", { name: "Reply" }));
    expect(screen.getByText("Quoting:")).toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "Northwind renews on May 14 with 140 seats and annual billing.",
      }),
    ).toBeInTheDocument();
    expect(messageBox()).toHaveFocus();

    // Clicking the quoted chip scrolls to the source message.
    const scrollSpy = vi.fn();
    atlasArticle.scrollIntoView = scrollSpy;
    await user.click(
      screen.getByRole("button", {
        name: "Northwind renews on May 14 with 140 seats and annual billing.",
      }),
    );
    expect(scrollSpy).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "Remove quote" }));
    expect(screen.queryByText("Quoting:")).not.toBeInTheDocument();

    // 2. Select text in Atlas's answer so SelectionQuoteBar appears and Ctrl+L quotes it.
    const answerNode = within(atlasArticle).getByText(/May 14 with 140 seats/).firstChild;
    if (!answerNode || answerNode.nodeType !== Node.TEXT_NODE) {
      throw new Error("expected text node inside atlas reply");
    }
    const text = answerNode.textContent ?? "";
    const start = text.indexOf("May 14 with 140 seats");
    const end = start + "May 14 with 140 seats".length;
    const range = document.createRange();
    range.setStart(answerNode, start);
    range.setEnd(answerNode, end);
    range.getBoundingClientRect = () =>
      ({
        top: 120,
        bottom: 140,
        left: 200,
        right: 340,
        width: 140,
        height: 20,
        x: 200,
        y: 120,
        toJSON: () => ({}),
      }) as DOMRect;

    const selection = window.getSelection();
    if (!selection) throw new Error("expected Selection API");
    act(() => {
      selection.removeAllRanges();
      selection.addRange(range);
      document.dispatchEvent(new Event("selectionchange"));
    });

    expect(screen.getByRole("button", { name: /Add to chat/ })).toBeInTheDocument();
    await act(async () => {
      fireEvent.keyDown(window, { key: "l", ctrlKey: true });
    });

    expect(screen.getByText("Quoting:")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "May 14 with 140 seats" })).toBeInTheDocument();

    // 3. Send a reply with the quote, clear the chip, and render [data-quoted] in Bubble.
    await user.click(messageBox());
    await user.type(messageBox(), "Confirm tier pricing before sending{Enter}");
    const run = await engine.nextRun();
    expect(run.prompt).toBe("> May 14 with 140 seats\n\nConfirm tier pricing before sending");
    expect(screen.queryByText("Quoting:")).not.toBeInTheDocument();

    const sentBubbles = [...sessionLog().querySelectorAll<HTMLElement>('article[data-role="rep"]')];
    const latest = sentBubbles.at(-1);
    if (!latest) throw new Error("expected sent user bubble");
    expect(latest.querySelector("[data-quoted]")).toHaveTextContent("May 14 with 140 seats");
    expect(within(latest).getByText("Confirm tier pricing before sending")).toBeVisible();

    // Copy on user bubble still copies the raw prompt string with quote.
    await user.click(within(latest).getByRole("button", { name: "Copy" }));
    expect(await navigator.clipboard.readText()).toBe(
      "> May 14 with 140 seats\n\nConfirm tier pricing before sending",
    );

    await engineDoes(() => run.complete("Confirmed annual enterprise tier."));
  });
});
