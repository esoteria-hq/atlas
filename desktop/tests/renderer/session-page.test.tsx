// The Session page in old Atlas's look: the title and "You asked", the rep's ink bubble and Atlas's
// answer, the step line, the keys under an answer, the composer, and Home's ask box.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, signIn, statuses } from "./open-main-window";
import { sessionLog, engineDoes, openSessionPage } from "./open-session";

const breadcrumb = () => screen.getByRole("navigation", { name: "Breadcrumb" });

/** Atlas's last answer in the transcript (the rep's message has its own Copy). */
const answer = () => {
  const answers = sessionLog().querySelectorAll<HTMLElement>('article[data-role="atlas"]');
  const last = answers[answers.length - 1];
  if (!last) throw new Error("no answer yet");
  return last;
};

describe("the Session page", () => {
  it("names the session, says when the rep asked and shows their words as an ink bubble", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    tomorrow.setHours(9, 30, 0, 0);
    vi.setSystemTime(tomorrow);
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "How is Acme doing?{Enter}");
    const run = await engine.nextRun();
    // No heading to see until the chat is named; a screen reader hears "New chat".
    const heading = screen.getByRole("heading", { level: 1, name: "New chat" });
    expect(within(heading).getByText("New chat")).toHaveClass("sr-only");
    expect(document.title).toBe("New chat · Chats · Atlas");
    expect(screen.getByText("You asked Atlas")).toBeInTheDocument();
    // R53: the day and time; "You asked" is said, not drawn.
    expect(within(sessionLog()).getByText("Today 9:30 am")).toBeInTheDocument();
    expect(within(sessionLog()).getByText("You asked")).toHaveClass("sr-only");
    expect(messageBox()).toHaveAttribute("placeholder", "Follow up");

    await engineDoes(() => engine.title(run.sessionId, "Acme account health"));
    const named = await screen.findByRole("heading", { level: 1, name: "Acme account health" });
    // The name fades in, held still when less motion is asked for.
    expect(within(named).getByText("Acme account health")).toHaveClass(
      "animate-name-in",
      "motion-reduce:animate-none",
    );
    expect(document.title).toBe("Acme account health · Chats · Atlas");
    // The bar names where the session sits (Chats); the page's own heading names the session.
    expect(within(breadcrumb()).getByText("Chats")).toBeInTheDocument();
    expect(breadcrumb().querySelector('[aria-current="page"]')).toHaveTextContent(
      "Acme account health",
    );
  });

  it("goes from the title straight to the conversation, with no Projects box", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "How is Acme doing?{Enter}");
    await engine.nextRun();
    expect(screen.queryByRole("region", { name: "Projects" })).not.toBeInTheDocument();
    expect(engine.requests.some((r) => r.method.startsWith("project."))).toBe(false);
  });

  it("under a finished answer: Copy, and Ask it again for a fresh one", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "How is Acme doing?{Enter}");
    const run = await engine.nextRun();
    expect(within(answer()).queryByRole("button", { name: "Copy" })).not.toBeInTheDocument();
    await engineDoes(() => run.complete("Acme renews in **March**."));

    await user.click(within(answer()).getByRole("button", { name: "Copy" }));
    expect(await navigator.clipboard.readText()).toBe("Acme renews in **March**.");
    expect(within(answer()).getByRole("button", { name: "Copied" })).toBeInTheDocument();

    await user.click(within(sessionLog()).getByRole("button", { name: "Ask it again" }));
    const again = await engine.nextRun();
    expect(again.prompt).toBe("How is Acme doing?");
    expect(again.replacing).not.toBeNull();
  });

  it("while Atlas works the orb moves under its reply, and no step it takes is listed", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Remember that I cover the Nordics{Enter}");
    const run = await engine.nextRun();
    const log = within(sessionLog());
    expect(log.getByRole("status", { name: "Atlas is working" })).toBeInTheDocument();

    await engineDoes(() =>
      run.toolStart(
        "c1",
        "memory",
        { action: "add", target: "user", content: "Covers the Nordics." },
        {
          doing: "Remembering “Covers the Nordics.” about you",
          did: "Remembered “Covers the Nordics.” about you",
        },
      ),
    );
    await engineDoes(() => run.toolComplete("c1", "memory", true, "Entry added."));
    expect(log.queryByRole("group", { name: "Atlas's steps" })).not.toBeInTheDocument();
    expect(log.queryByText(/Covers the Nordics/)).not.toBeInTheDocument();

    await engineDoes(() => run.send("Saved: you cover the Nordics."));
    await engineDoes(() => run.complete());
    expect(log.getByText("Saved: you cover the Nordics.")).toBeInTheDocument();
    expect(log.queryByRole("status", { name: "Atlas is working" })).not.toBeInTheDocument();
  });

  it("while Atlas works Stop sits where Send was, and Escape stops it without leaving", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "How is Acme doing?{Enter}");
    await engine.nextRun();
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send" })).not.toBeInTheDocument();

    await user.type(messageBox(), "Only the renewal");
    expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
    await user.clear(messageBox());

    await user.keyboard("{Escape}");
    expect(await within(sessionLog()).findByText("Stopped before it answered.")).toBeVisible();
    expect(screen.getByRole("heading", { level: 1 })).toHaveAccessibleName("New chat");
  });

  it("what the user typed but didn't send waits in that session's box, with the caret after it", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    const { user, messageBox } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "Acme" }));
    await waitFor(() => expect(messageBox()).toHaveAccessibleName("Message Atlas"));
    await user.type(messageBox(), "And the renewal");

    await user.click(screen.getByRole("button", { name: "Globex" }));
    await waitFor(() => expect(messageBox()).toHaveValue(""));
    await user.click(screen.getByRole("button", { name: "Acme" }));
    await waitFor(() => expect(messageBox()).toHaveValue("And the renewal"));
    const box = messageBox() as HTMLTextAreaElement;
    expect(box).toHaveFocus();

    // Chromium leaves a returning box's caret at the start of the kept words (ESO-915), where
    // jsdom leaves it at their end: put it where the user's browser does, then open the chat
    // again, the press an arrival takes. The caret goes after the words, so the next character
    // continues them.
    box.setSelectionRange(0, 0);
    await user.click(screen.getByRole("button", { name: "Acme" }));
    expect(box.selectionStart).toBe("And the renewal".length);
    await user.type(box, "x");
    expect(box).toHaveValue("And the renewalx");
  });

  it("Home's ask box keeps the rep's words when Atlas can't be reached, and says why", async () => {
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "unreachable";
    const { user } = await openMainWindow({ engine });
    // With nothing typed there is nothing to send: the box shows the ⌥ Space keys instead.
    expect(screen.queryByRole("button", { name: "Start" })).not.toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Ask Atlas" }), "Draft a note to Acme");
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(statuses()).toContain(
      "Atlas hasn't answered yet, so it can't answer yet. Ask again when it's back.",
    );
    expect(screen.getByRole("textbox", { name: "Ask Atlas" })).toHaveValue("Draft a note to Acme");
  });

  it("Home's ask box starts a new session with the rep's words", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    await user.type(screen.getByRole("textbox", { name: "Ask Atlas" }), "Draft a note to Acme");
    await user.click(screen.getByRole("button", { name: "Start" }));

    const run = await engine.nextRun();
    expect(run.prompt).toBe("Draft a note to Acme");
    expect(within(sessionLog()).getByText("Draft a note to Acme")).toBeInTheDocument();
  });
});
