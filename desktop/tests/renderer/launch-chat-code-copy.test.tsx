import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Markdown } from "../../src/renderer/components/markdown";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const sampleFile = (name: string) => new File(["hello world"], name, { type: "text/plain" });

describe("Launch-4 chat and markdown fixes", () => {
  it("enables Home AskBox Start for attachment-only messages", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    const input = await screen.findByLabelText("Files to attach");
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();

    await user.upload(input, sampleFile("brief.txt"));
    const start = await screen.findByRole("button", { name: "Start" });
    expect(start).toBeEnabled();

    await user.click(start);
    const run = await engine.nextRun();
    expect(run.prompt).toBe("");
    const submitted = engine.requests.find((request) => request.method === "prompt.submit");
    expect(submitted?.params).toMatchObject({
      session_id: run.sessionId,
      file_ids: ["mf-1"],
    });
  });

  it("renders a Copy button on Markdown code blocks and copies the code text", async () => {
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    render(<Markdown text={"```ts\nconst answer = 42;\n```"} />);

    const copyBtn = screen.getByRole("button", { name: "Copy code block" });
    await user.click(copyBtn);

    expect(writeText).toHaveBeenCalledWith("const answer = 42;\n");
    expect(await screen.findByRole("button", { name: "Copied code block" })).toHaveTextContent(
      "Copied",
    );
  });
});
