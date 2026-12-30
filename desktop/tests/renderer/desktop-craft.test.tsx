// Desktop craft pack (#41): smart typography, :emoji: picker, Markdown continuation,
// Send with ⌘↵ / Ctrl+↵, ⌘/ shortcuts modal, divider reset, Cancel-first focus, pop-out chats.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  activeEmojiQuery,
  applyEmojiChoice,
  applySmartTypography,
  continueMarkdownLine,
} from "../../src/renderer/app/session/composer-craft";
import { PaneDivider } from "../../src/renderer/app/side-pane/PaneDivider";
import { Modal } from "../../src/renderer/components/modal";
import { Confirm } from "../../src/renderer/app/settings/settings-parts";
import { PromptField } from "../../src/renderer/components/ui/prompt-field";
import { $sendWithModEnter, setSendWithModEnter } from "../../src/renderer/store/composer-prefs";
import { createNavigator } from "../../src/renderer/store/nav";
import { createSidePane, SidePaneContext } from "../../src/renderer/store/side-pane";
import { engineWith, open } from "./work-fixtures";

afterEach(() => {
  setSendWithModEnter(false);
  localStorage.clear();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});

describe("composer-craft helpers", () => {
  it("replaces -> with → on space outside inline code spans", () => {
    expect(applySmartTypography("Next -> ", 8)).toEqual({ text: "Next → ", caret: 7 });
    expect(applySmartTypography("`a -> `", 6)).toBeNull();
    expect(applySmartTypography("`a` -> ", 7)).toEqual({ text: "`a` → ", caret: 6 });
    expect(applySmartTypography("Hello ", 6)).toBeNull();
  });

  it("matches :emoji queries and inserts the chosen emoji with a trailing space", () => {
    const match = activeEmojiQuery("Ship it :roc", 12);
    expect(match).not.toBeNull();
    expect(match?.query).toBe("roc");
    expect(match?.items[0]?.emoji).toBe("🚀");

    expect(activeEmojiQuery("http://example.com:80", 21)).toBeNull();
    expect(activeEmojiQuery("Ship it :", 9)).toBeNull();

    if (match) {
      expect(applyEmojiChoice("Ship it :roc", match, "🚀")).toEqual({
        text: "Ship it 🚀 ",
        caret: 11,
      });
    }
  });

  it("continues bullet, numbered, and quote lines and clears empty markers", () => {
    expect(continueMarkdownLine("- first item", 12)).toEqual({
      text: "- first item\n- ",
      caret: 15,
    });
    expect(continueMarkdownLine("1. step one", 11)).toEqual({
      text: "1. step one\n2. ",
      caret: 15,
    });
    expect(continueMarkdownLine("> quoted line", 13)).toEqual({
      text: "> quoted line\n> ",
      caret: 16,
    });
    expect(continueMarkdownLine("- ", 2)).toEqual({ text: "", caret: 0 });
    expect(continueMarkdownLine("3. ", 3)).toEqual({ text: "", caret: 0 });
    expect(continueMarkdownLine("> ", 2)).toEqual({ text: "", caret: 0 });
    expect(continueMarkdownLine("plain sentence", 14)).toBeNull();
  });
});

describe("PromptField send key mode", () => {
  it("submits on Enter by default and requires Mod+Enter when sendWithModEnter is enabled", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    const { rerender } = render(
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
      >
        <PromptField aria-label="Ask" value="Hello" onChange={() => {}} />
      </form>,
    );
    const field = screen.getByRole("textbox", { name: "Ask" });
    await user.click(field);
    await user.keyboard("{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);

    rerender(
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
      >
        <PromptField aria-label="Ask" value="Hello" sendWithModEnter onChange={() => {}} />
      </form>,
    );
    await user.keyboard("{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);

    fireEvent.keyDown(field, { key: "Enter", ctrlKey: true });
    expect(onSubmit).toHaveBeenCalledTimes(2);

    fireEvent.keyDown(field, { key: "Enter", metaKey: true });
    expect(onSubmit).toHaveBeenCalledTimes(3);
  });
});

describe("PaneDivider reset", () => {
  function DividerHarness({ sidePane }: { sidePane: ReturnType<typeof createSidePane> }) {
    const ref = useRef<HTMLDivElement>(null);
    return (
      <SidePaneContext value={sidePane}>
        <div style={{ width: 1200 }}>
          <div ref={ref} style={{ width: 480 }}>
            <PaneDivider pane={ref} />
          </div>
        </div>
      </SidePaneContext>
    );
  }

  it("resets split width on double-click and Home key", async () => {
    const user = userEvent.setup();
    const sidePane = createSidePane();
    sidePane.setWidth(520);
    expect(sidePane.$width.get()).toBe(520);

    render(<DividerHarness sidePane={sidePane} />);
    const separator = screen.getByRole("separator", { name: "Resize the side pane" });

    await user.dblClick(separator);
    expect(sidePane.$width.get()).toBeNull();

    act(() => sidePane.setWidth(460));
    expect(sidePane.$width.get()).toBe(460);
    separator.focus();
    await user.keyboard("{Home}");
    expect(sidePane.$width.get()).toBeNull();
  });
});

describe("Shell shortcuts modal and focus restoration", () => {
  it("opens on Ctrl+/, toggles Send with Mod+Enter, and restores focus on Escape", async () => {
    const engine = engineWith();
    const { user } = await open(engine, "Sales");

    const askButton = screen.getByRole("button", { name: /Search or ask/ });
    askButton.focus();
    expect(document.activeElement).toBe(askButton);

    fireEvent.keyDown(window, { key: "/", code: "Slash", ctrlKey: true });
    const dialog = await screen.findByRole("dialog", { name: "Keyboard shortcuts" });
    expect(within(dialog).getByText("Navigation")).toBeInTheDocument();
    expect(within(dialog).getByText("Composer")).toBeInTheDocument();

    const toggle = within(dialog).getByRole("switch", { name: /Send with/ });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    await user.click(toggle);
    expect($sendWithModEnter.get()).toBe(true);
    expect(toggle).toHaveAttribute("aria-checked", "true");

    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Keyboard shortcuts" })).toBeNull(),
    );
    expect(document.activeElement).toBe(askButton);
  });
});

describe("Cancel-first focus and pop-out chat windows", () => {
  it("focuses the Keep button first on Delete chat and Forget confirmations", async () => {
    const engine = engineWith();
    engine.stored.store("chat-guard", "atlas", "Quarterly forecast");
    engine.title("chat-guard", "Quarterly forecast");

    const { user } = await open(engine, "Sales");
    const chatRow = await within(screen.getByRole("navigation", { name: "Atlas" })).findByRole(
      "button",
      { name: "Quarterly forecast" },
    );

    await user.pointer({ target: chatRow, keys: "[MouseRight]" });
    await user.click(await screen.findByRole("menuitem", { name: "Delete" }));
    const keepButton = await screen.findByRole("button", { name: "Keep it" });
    await waitFor(() => expect(document.activeElement).toBe(keepButton));
    await user.keyboard("{Escape}");
  });

  it("focuses the keep button first in Settings Confirm drawers", async () => {
    render(
      <Confirm
        title="Forget everything?"
        keep="Keep everything"
        go="Forget everything"
        going="Forgetting…"
        busy={false}
        offline={false}
        onKeep={() => {}}
        onGo={() => {}}
      >
        <p>This removes everything Atlas remembered.</p>
      </Confirm>,
    );
    const keep = await screen.findByRole("button", { name: "Keep everything" });
    await waitFor(() => expect(document.activeElement).toBe(keep));
  });

  it("starts a window in its first empty field, or in the window, never on Close", async () => {
    const { unmount } = render(
      <Modal title="New meeting" onClose={() => {}}>
        <input aria-label="Where" defaultValue="Acme" />
        <input aria-label="Name" />
      </Modal>,
    );
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Name" })).toHaveFocus());
    unmount();
    render(
      <Modal title="About Priya" onClose={() => {}}>
        <p>Research</p>
      </Modal>,
    );
    await waitFor(() => expect(screen.getByRole("dialog", { name: "About Priya" })).toHaveFocus());
  });

  it("opens a chat in a new desktop window from SessionMenu and reads pop-out URL params", async () => {
    const engine = engineWith();
    engine.stored.store("chat-pop", "atlas", "Board deck notes");
    engine.title("chat-pop", "Board deck notes");

    const { user } = await open(engine, "Sales");
    const openChatWindow = vi.fn();
    window.atlas.mainWindow.openChatWindow = openChatWindow;

    const chatRow = await within(screen.getByRole("navigation", { name: "Atlas" })).findByRole(
      "button",
      { name: "Board deck notes" },
    );
    await user.pointer({ target: chatRow, keys: "[MouseRight]" });
    await user.click(await screen.findByRole("menuitem", { name: "Open in new window" }));
    expect(openChatWindow).toHaveBeenCalledWith("chat-pop");

    sessionStorage.clear();
    window.history.replaceState(null, "", "/?section=session&id=chat-pop");
    const nav = createNavigator("home");
    expect(nav.$nav.get()).toMatchObject({ section: "session", id: "chat-pop" });
  });
});
