// The accessibility floor (FIX-SPEC-R5 R28, REDESIGN-R5 13): an open document's own headings sit
// under the page's one h1; a message's keys are one toolbar, one Tab stop, walked by the arrows.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { Markdown } from "../../src/renderer/components/markdown";
import { useToolbar } from "../../src/renderer/components/use-toolbar";

it("steps a document's own headings down a level inside the reader", () => {
  render(<Markdown text={"# First move\n\nCall Priya.\n\n## The day\n\nThree meetings."} inner />);
  expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
  expect(screen.getByRole("heading", { level: 2, name: "First move" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 3, name: "The day" })).toBeInTheDocument();
});

it("keeps an answer's headings as written", () => {
  render(<Markdown text={"# First move"} />);
  expect(screen.getByRole("heading", { level: 1, name: "First move" })).toBeInTheDocument();
});

function Keys() {
  const { ref: barRef, onKeyDown: barKeys, onFocus: barFocus } = useToolbar<HTMLDivElement>();
  return (
    <>
      <button type="button">Before</button>
      <div
        ref={barRef}
        role="toolbar"
        aria-label="Message actions"
        onKeyDown={barKeys}
        onFocus={barFocus}
      >
        <button type="button">Edit message</button>
        <button type="button">Copy</button>
        <button type="button">Send again</button>
      </div>
      <button type="button">After</button>
    </>
  );
}

it("makes a message's keys one Tab stop the arrows walk", async () => {
  const user = userEvent.setup();
  render(<Keys />);
  await user.click(screen.getByRole("button", { name: "Before" }));
  await user.tab();
  expect(screen.getByRole("button", { name: "Edit message" })).toHaveFocus();
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("button", { name: "Copy" })).toHaveFocus();
  await user.keyboard("{End}");
  expect(screen.getByRole("button", { name: "Send again" })).toHaveFocus();
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("button", { name: "Edit message" })).toHaveFocus();
  await user.tab();
  expect(screen.getByRole("button", { name: "After" })).toHaveFocus();
  // Back in, on the key last used.
  await user.tab({ shift: true });
  expect(screen.getByRole("button", { name: "Edit message" })).toHaveFocus();
});
