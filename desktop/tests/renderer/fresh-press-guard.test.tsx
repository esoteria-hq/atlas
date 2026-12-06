// A key that acts takes only a fresh press (fresh-press-guard.ts): one guard on each page's window
// (the main window, the pill, a Canvas) refuses the repeats of a held Return, and of a held Space
// on a key, before any button, link, form or field hears them. Ordinary held keys still work: a
// held Space types spaces in a field, held arrows walk a list, a held letter or Backspace edits, and
// a fresh press after a held one still presses once.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { jsx } from "react/jsx-runtime";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as kit from "../../src/canvas/kit";
import { type CanvasModule, mount } from "../../src/canvas/runtime";
import { CardFrame, CardMainKey } from "../../src/renderer/components/card-frame";
import { guardKeys } from "../../src/renderer/components/fresh-press-guard";
import { PromptField } from "../../src/renderer/components/ui/prompt-field";
import { Textarea } from "../../src/renderer/components/ui/textarea";
import { ROVING_ROW, useRovingList } from "../../src/renderer/components/use-roving-list";
import { routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, shownCard } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

const repeat = (element: Element, init: Partial<KeyboardEventInit> = {}) =>
  fireEvent.keyDown(element, { key: "Enter", code: "Enter", repeat: true, ...init });
const fresh = (element: Element) => fireEvent.keyDown(element, { key: "Enter", code: "Enter" });

/** One repeat of a held Return, as the browser sends it: the keydown, then the press a button
 * takes on Return unless the keydown was refused (jsdom presses nothing itself). */
function heldRepeat(element: Element) {
  if (repeat(element) && element instanceof HTMLButtonElement) element.click();
}
/** A fresh Return on a button, as the browser sends it. */
function freshPress(element: Element) {
  if (fresh(element) && element instanceof HTMLButtonElement) element.click();
}
/** Space let go over `element`: the browser presses a button then, unless refused. */
function spaceUp(element: Element) {
  if (fireEvent.keyUp(element, { key: " ", code: "Space" }) && element instanceof HTMLButtonElement)
    element.click();
}

const settle = () => new Promise((done) => setTimeout(done, 30));

function People({ names }: { names: readonly string[] }) {
  const rows = useRovingList<HTMLUListElement>();
  return (
    <ul ref={rows.ref} onKeyDown={rows.onKeyDown} onFocus={rows.onFocus}>
      {names.map((name) => (
        <li key={name}>
          <button type="button" {...ROVING_ROW}>
            {name}
          </button>
        </li>
      ))}
    </ul>
  );
}

describe("one guard on the window: raw keys, links and forms", () => {
  let off: () => void;
  beforeEach(() => {
    off = guardKeys(window);
  });
  afterEach(() => off());

  it("a held Return's repeats press no raw button or link and submit no raw form", () => {
    const submitted = vi.fn((event: { preventDefault: () => void }) => event.preventDefault());
    const pressed = vi.fn();
    const followed = vi.fn();
    render(
      <>
        <button type="button" onClick={pressed}>
          Book
        </button>
        <a href="https://example.com/pay" onKeyDown={followed}>
          Pay
        </a>
        <form aria-label="A form" onSubmit={submitted}>
          <input aria-label="One line" />
          <textarea aria-label="Lines" />
        </form>
      </>,
    );
    const book = screen.getByRole("button", { name: "Book" });
    for (let i = 0; i < 5; i++) heldRepeat(book);
    expect(pressed).not.toHaveBeenCalled();
    expect(repeat(screen.getByRole("link", { name: "Pay" }))).toBe(false);
    expect(followed).not.toHaveBeenCalled();
    expect(repeat(screen.getByRole("textbox", { name: "One line" }))).toBe(false);
    expect(submitted).not.toHaveBeenCalled();
    // A held Shift+Return in a text area only types new lines.
    const lines = screen.getByRole("textbox", { name: "Lines" });
    fireEvent.keyDown(lines, { key: "Enter", shiftKey: true });
    expect(repeat(lines, { shiftKey: true })).toBe(true);
  });

  it("does not eat a fresh press: one fresh Return presses once, before and after a held one", () => {
    const pressed = vi.fn();
    render(
      <button type="button" onClick={pressed}>
        Book
      </button>,
    );
    const book = screen.getByRole("button", { name: "Book" });
    freshPress(book);
    expect(pressed).toHaveBeenCalledTimes(1);
    for (let i = 0; i < 5; i++) heldRepeat(book);
    expect(pressed).toHaveBeenCalledTimes(1);
    fireEvent.keyUp(book, { key: "Enter", code: "Enter" });
    freshPress(book);
    expect(pressed).toHaveBeenCalledTimes(2);
    // A Space pressed and let go on the key presses it once.
    fireEvent.keyDown(book, { key: " ", code: "Space" });
    spaceUp(book);
    expect(pressed).toHaveBeenCalledTimes(3);
  });

  it("a Space let go on a key it did not go down on presses nothing; one made on it does", () => {
    const yes = vi.fn();
    render(
      <>
        <button type="button">Elsewhere</button>
        <button type="button" onClick={yes}>
          Book
        </button>
      </>,
    );
    const book = screen.getByRole("button", { name: "Book" });
    fireEvent.keyDown(screen.getByRole("button", { name: "Elsewhere" }), { key: " " });
    book.focus();
    spaceUp(book);
    expect(yes).not.toHaveBeenCalled();
    fireEvent.keyDown(book, { key: " " });
    spaceUp(book);
    expect(yes).toHaveBeenCalledTimes(1);
  });

  it("ordinary held keys still work in a field: Space, letters, Backspace and arrows repeat", () => {
    render(<input aria-label="Name" />);
    const field = screen.getByRole("textbox", { name: "Name" });
    for (const key of [" ", "a", "Backspace", "ArrowLeft", "ArrowRight"])
      for (let i = 0; i < 5; i++)
        expect(fireEvent.keyDown(field, { key, repeat: true })).toBe(true);
  });

  it("a held Return in a field where it types new lines repeats: a text area and a document", () => {
    render(
      <>
        <Textarea aria-label="Notes" />
        <div contentEditable suppressContentEditableWarning role="textbox" aria-label="Document" />
      </>,
    );
    for (const name of ["Notes", "Document"]) {
      const field = screen.getByRole("textbox", { name });
      for (const shiftKey of [false, true]) {
        expect(fireEvent.keyDown(field, { key: "Enter", shiftKey })).toBe(true);
        for (let i = 0; i < 5; i++) expect(repeat(field, { shiftKey })).toBe(true);
        fireEvent.keyUp(field, { key: "Enter" });
      }
    }
  });

  it("a Return held from the key that opened a field types nothing in it", () => {
    render(
      <>
        <button type="button">Edit</button>
        <Textarea aria-label="Notes" />
      </>,
    );
    fresh(screen.getByRole("button", { name: "Edit" }));
    const notes = screen.getByRole("textbox", { name: "Notes" });
    for (let i = 0; i < 5; i++) expect(repeat(notes)).toBe(false);
  });

  it("a held Return still never acts in a field that sends on Return, or with ⌘ or Ctrl", () => {
    render(
      <>
        <PromptField aria-label="Message Atlas" />
        <Textarea aria-label="Notes" />
        <button type="button">Send</button>
      </>,
    );
    const heldFrom = (element: Element, init: Partial<KeyboardEventInit> = {}) => {
      fireEvent.keyDown(element, { key: "Enter", code: "Enter", ...init });
      return repeat(element, init);
    };
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    expect(heldFrom(box)).toBe(false);
    // Shift+Return types new lines in the composer, held or not.
    expect(heldFrom(box, { shiftKey: true })).toBe(true);
    const notes = screen.getByRole("textbox", { name: "Notes" });
    expect(heldFrom(notes, { metaKey: true })).toBe(false);
    expect(heldFrom(notes, { ctrlKey: true })).toBe(false);
    expect(heldFrom(screen.getByRole("button", { name: "Send" }), { metaKey: true })).toBe(false);
  });

  it("a held Space off a key still pages and moves: the page, a scroll area, a slider, a select", () => {
    render(
      <>
        <div role="region" aria-label="Scroll area" tabIndex={0} />
        <input type="range" aria-label="Volume" />
        <select aria-label="Keep in">
          <option>One</option>
        </select>
      </>,
    );
    for (const element of [
      document.body,
      screen.getByRole("region", { name: "Scroll area" }),
      screen.getByRole("slider", { name: "Volume" }),
      screen.getByRole("combobox", { name: "Keep in" }),
    ])
      for (let i = 0; i < 5; i++)
        expect(fireEvent.keyDown(element, { key: " ", code: "Space", repeat: true })).toBe(true);
  });

  it("a held Return off a key passes (it acts on nothing there)", () => {
    render(<div role="region" aria-label="Scroll area" tabIndex={0} />);
    const area = screen.getByRole("region", { name: "Scroll area" });
    fresh(area);
    expect(repeat(area)).toBe(true);
  });

  it("held arrows still walk a list, row after row", () => {
    render(<People names={["Ana", "Ben", "Cy", "Dee", "Eve"]} />);
    const first = screen.getByRole("button", { name: "Ana" });
    act(() => first.focus());
    fireEvent.keyDown(first, { key: "ArrowDown" });
    for (let i = 0; i < 3; i++)
      fireEvent.keyDown(document.activeElement as Element, { key: "ArrowDown", repeat: true });
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Eve" }));
    for (let i = 0; i < 4; i++)
      fireEvent.keyDown(document.activeElement as Element, { key: "ArrowUp", repeat: true });
    expect(document.activeElement).toBe(first);
  });

  it("the Screen's take-over hears held keys", () => {
    const heard = vi.fn();
    render(<div data-keys-pass="" tabIndex={0} aria-label="Screen" onKeyDown={heard} />);
    expect(repeat(screen.getByLabelText("Screen"))).toBe(true);
    expect(heard).toHaveBeenCalledTimes(1);
  });

  it("a card's main key is never pressed by held keys, and a fresh Return presses it once", () => {
    const yes = vi.fn();
    render(
      <CardFrame id="c1" label="A card">
        <button type="button">Not now</button>
        <CardMainKey onClick={yes}>Send</CardMainKey>
      </CardFrame>,
    );
    const key = screen.getByRole("button", { name: "Send" });
    key.focus();
    for (let i = 0; i < 5; i++) heldRepeat(key);
    fireEvent.keyDown(screen.getByRole("button", { name: "Not now" }), { key: " " });
    key.focus();
    spaceUp(key);
    expect(yes).not.toHaveBeenCalled();
    freshPress(key);
    expect(yes).toHaveBeenCalledTimes(1);
  });
});

describe("the main window installs the guard itself", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 9, 12, 8, 0));
  });
  afterEach(() => vi.useRealTimers());

  it("Calendar's send-link field: repeats never send; a fresh Return sends once", async () => {
    const engine = new FakeEngine();
    engine.calendar.accounts = [{ id: "user", address: "user@example.com", provider: "google" }];
    engine.calendar.meetings = [
      {
        id: "buyer",
        title: "Buyer call",
        start: new Date(2026, 9, 12, 9).toISOString(),
        end: new Date(2026, 9, 12, 10).toISOString(),
        attendees: ["buyer@example.com"],
        join_url: "https://meet.google.com/abc-defg-hij",
        transcript_state: "absent",
        brief_state: "absent",
        write_up_state: "absent",
      },
    ];
    engine.calendar.draftRefusal = "The engine said no.";
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
    await railTo(user, "Calendar");
    await user.click(await screen.findByRole("button", { name: "Send the link" }));
    const field = screen.getByRole("textbox", { name: "Email to send the link to" });
    await user.type(field, "raj@acme.com");
    const sends = () => engine.requests.filter((r) => r.method === "calendar.send_link");
    for (let i = 0; i < 6; i++) repeat(field);
    await settle();
    expect(sends()).toEqual([]);
    fresh(field);
    await screen.findByText(/couldn't draft the email/i);
    for (let i = 0; i < 6; i++) repeat(field);
    await settle();
    expect(sends()).toHaveLength(1);
  });

  it("a Result's ask box: repeats never ask; a fresh Return asks once", async () => {
    const engine = new FakeEngine();
    routineRun(
      engine,
      "monday-run",
      "Monday pipeline",
      { title: "Monday pipeline" },
      { result: "Three quiet deals." },
    );
    const { user } = await openMainWindow({ engine });
    const card = within(await shownCard("Monday pipeline"));
    await user.click(card.getByRole("button", { name: "Ask Atlas" }));
    const box = card.getByRole("textbox", { name: "Ask Atlas about this result" });
    await user.type(box, "Why?");
    const asks = () => engine.requests.filter((r) => r.method === "execution.ask");
    for (let i = 0; i < 6; i++) repeat(box);
    await settle();
    expect(asks()).toEqual([]);
    fresh(box);
    await waitFor(() => expect(asks()).toHaveLength(1));
  });

  it("a held Return landing in a chat's composer never sends; a held Space still types", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme",
    );
    await openMainWindow({ engine });
    await openFromRail("Acme");
    await within(sessionLog()).findByText("Acme renews in March.");
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    fireEvent.change(box, { target: { value: "Not ready to send" } });
    const sent = engine.repMessageIds("acme").length;
    act(() => box.focus());
    for (let i = 0; i < 6; i++) repeat(box);
    for (let i = 0; i < 3; i++)
      expect(fireEvent.keyDown(box, { key: " ", repeat: true })).toBe(true);
    await act(async () => {
      await new Promise((done) => setTimeout(done, 50));
    });
    expect(engine.repMessageIds("acme")).toHaveLength(sent);
    expect(box).toHaveValue("Not ready to send");
  });
});

it("a Canvas's reply button (mount installs the guard): one reply for a held Return", async () => {
  document.body.innerHTML = '<div id="canvas"></div>';
  const told: unknown[] = [];
  const heard = (event: MessageEvent<unknown>) => told.push(event.data);
  window.addEventListener("message", heard);
  const replying: CanvasModule = (_require, exports) => {
    exports.default = () =>
      jsx(kit.Page, {
        title: "Acme",
        children: jsx(kit.ReplyButton, { label: "Draft it", text: "Draft it" }),
      });
  };
  const returnDown = (element: HTMLElement, isRepeat: boolean) => {
    const pressed = fireEvent.keyDown(element, { key: "Enter", code: "Enter", repeat: isRepeat });
    if (pressed) element.click();
  };
  try {
    await act(async () => mount(replying, { theme: "light" }));
    const key = screen.getByRole("button", { name: "Draft it" });
    key.focus();
    await act(async () => {
      returnDown(key, false);
      for (let i = 0; i < 20; i += 1) returnDown(key, true);
    });
    await waitFor(() => expect(told).toHaveLength(1));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(told).toEqual([{ atlasCanvas: { kind: "reply", text: "Draft it" } }]);
  } finally {
    window.removeEventListener("message", heard);
  }
});

describe("a tile that presses its key on Return (merge B1)", () => {
  let off: () => void;
  beforeEach(() => {
    off = guardKeys(window);
  });
  afterEach(() => off());

  it("a held Return on a Connectors tile presses its Connect once, a fresh press once more", async () => {
    const { AppTile } = await import("../../src/renderer/app/connectors/connector-parts");
    const connect = vi.fn();
    render(
      <AppTile
        name="Slack"
        mark={null}
        line="Messages"
        locked={false}
        connect={{ label: "Connect Slack", onClick: connect }}
      />,
    );
    const tile = screen.getByRole("article", { name: "Slack" });
    fresh(tile);
    for (let i = 0; i < 20; i++) repeat(tile);
    expect(connect).toHaveBeenCalledTimes(1);
    fireEvent.keyUp(tile, { key: "Enter", code: "Enter" });
    fresh(tile);
    expect(connect).toHaveBeenCalledTimes(2);
  });
});

// F6 (SAFETY-READ-B1): a refused repeat stops there: no other window listener hears it either.
describe("a refused repeat reaches no other window listener (F6)", () => {
  let off: () => void;
  beforeEach(() => {
    off = guardKeys(window);
  });
  afterEach(() => off());

  it("a capture listener on the window added after the guard hears a fresh Return, not its repeats", () => {
    const heard: boolean[] = [];
    const listen = (event: KeyboardEvent) => {
      if (event.key === "Enter") heard.push(event.repeat);
    };
    window.addEventListener("keydown", listen, true);
    render(
      <button type="button" onClick={() => undefined}>
        Book
      </button>,
    );
    const key = screen.getByRole("button", { name: "Book" });
    fresh(key);
    for (let i = 0; i < 3; i++) repeat(key);
    window.removeEventListener("keydown", listen, true);
    expect(heard).toEqual([false]);
  });
});
