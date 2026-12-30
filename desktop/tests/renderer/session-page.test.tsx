// The Session page in old Atlas's look.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, signIn, statuses, reachAtlas } from "./open-main-window";
import { sessionLog, engineDoes, openSessionPage } from "./open-session";

const answer = () => {
  const answers = sessionLog().querySelectorAll<HTMLElement>('article[data-role="atlas"]');
  const last = answers[answers.length - 1];
  if (!last) throw new Error("no answer yet");
  return last;
};

describe("the Session page", () => {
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
    expect(
      await within(sessionLog()).findByText("You stopped this before Atlas answered."),
    ).toBeVisible();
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

    // Chromium leaves a returning box's caret at the start of the kept words, jsdom at their end:
    // put it where Chromium does.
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
    reachAtlas();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
    await user.type(screen.getByRole("textbox", { name: "Ask Atlas" }), "Draft a note to Acme");
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(statuses()).toContain(
      "Atlas hasn't answered yet, so it can't answer yet. Ask again when it's back.",
    );
    expect(screen.getByRole("textbox", { name: "Ask Atlas" })).toHaveValue("Draft a note to Acme");
  });
  it("underlines pasted web links in sent user bubbles and follow-up corrections while keeping plain text for Copy", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    const prompt =
      "Check https://www.langchain.com/blog/building-persistent-agents. Also www.example.com/docs and javascript:alert(1)";
    await user.type(messageBox(), `${prompt}{Enter}`);
    const run = await engine.nextRun();

    // allow-word: rep
    const sent = sessionLog().querySelector<HTMLElement>('article[data-role="rep"]');
    if (!sent) throw new Error("expected user message");
    const links = within(sent).getAllByRole("link");
    expect(links).toHaveLength(2);
    expect(links[0]).toHaveTextContent("https://www.langchain.com/blog/building-persistent-agents");
    expect(links[0]).toHaveAttribute(
      "href",
      "https://www.langchain.com/blog/building-persistent-agents",
    );
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noreferrer");
    expect(links[0]).toHaveClass("underline", "underline-offset-[3px]");

    expect(links[1]).toHaveTextContent("www.example.com/docs");
    expect(links[1]).toHaveAttribute("href", "https://www.example.com/docs");
    expect(links[1]).toHaveClass("underline", "underline-offset-[3px]");

    await user.click(within(sent).getByRole("button", { name: "Copy" }));
    expect(await navigator.clipboard.readText()).toBe(prompt);

    await engineDoes(() => run.delta("Looking into it "));
    await user.type(messageBox(), "Compare with https://example.org/spec!{Enter}");
    await waitFor(() =>
      expect(run.corrections).toEqual(["Compare with https://example.org/spec!"]),
    );

    const steerLink = within(answer()).getByRole("link", { name: "https://example.org/spec" });
    expect(steerLink).toHaveAttribute("href", "https://example.org/spec");
    expect(steerLink).toHaveAttribute("target", "_blank");
    expect(steerLink).toHaveAttribute("rel", "noreferrer");
    expect(steerLink).toHaveClass("underline", "underline-offset-[3px]");
  });
});
