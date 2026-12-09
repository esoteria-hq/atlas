import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createElectronClipboard,
  type ElectronClipboardApi,
  type ReadableClipboardItem,
} from "../../src/main/dictate/clipboard";
import { deliver } from "../../src/main/dictate/deliver";
import { FakeHelper } from "./take-harness";

interface FakeItem extends ReadableClipboardItem<string> {
  readonly data?: Record<string, string>;
}

function makeFakeClipboard(initial: FakeItem[] = []) {
  let currentText = "";
  let currentItems = initial;
  let cleared = 0;
  const writtenItems: FakeItem[][] = [];
  const api: ElectronClipboardApi<string, FakeItem> = {
    read: async () => currentItems,
    readText: async () => currentText,
    writeText: async (text) => {
      currentText = text;
    },
    write: async (items) => {
      currentItems = items;
      writtenItems.push(items);
    },
    clear: () => {
      cleared += 1;
      currentItems = [];
      currentText = "";
    },
  };
  const makeItem = (data: Record<string, string>): FakeItem => {
    if (Object.keys(data).length === 0) throw new TypeError("empty ClipboardItem");
    return {
      types: Object.keys(data),
      data,
      getType: async (type) => {
        const value = data[type];
        if (value === undefined) throw new Error(`missing ${type}`);
        return value;
      },
    };
  };
  return {
    api,
    makeItem,
    get text() {
      return currentText;
    },
    get cleared() {
      return cleared;
    },
    writtenItems,
  };
}

describe("dictation clipboard snapshot and restore", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("still auto-pastes and restores readable formats when one MIME type rejects getType", async () => {
    const fake = makeFakeClipboard([
      {
        types: ["text/plain", "electron application/osclipboard;format=public.file-url"],
        getType: async (type) => {
          if (type === "text/plain") return "copied earlier";
          throw new Error("unsupported pasteboard representation");
        },
      },
    ]);
    const helper = new FakeHelper();
    helper.insertResult = "not_insertable";

    const result = await deliver({
      text: "Dictated sentence.",
      appAtStart: "Mail",
      helper,
      clipboard: createElectronClipboard(fake.api, fake.makeItem),
      active: () => true,
    });

    expect(result).toEqual({ outcome: "pasted" });
    expect(helper.pastes).toBe(1);
    expect(fake.text).toBe("Dictated sentence.");
    await vi.advanceTimersByTimeAsync(300);
    expect(fake.writtenItems).toHaveLength(1);
    expect(fake.writtenItems[0]?.[0]?.data).toEqual({ "text/plain": "copied earlier" });
  });

  it("still auto-pastes and keeps valid formats when ClipboardItem rejects one exotic format", async () => {
    const fake = makeFakeClipboard([
      {
        types: ["text/plain", "image/x-exotic"],
        getType: async (type) => (type === "text/plain" ? "kept text" : "raw"),
      },
    ]);
    const strictMake = (data: Record<string, string>): FakeItem => {
      if ("image/x-exotic" in data) throw new TypeError("unsupported type image/x-exotic");
      return fake.makeItem(data);
    };
    const helper = new FakeHelper();
    helper.insertResult = "not_insertable";

    const result = await deliver({
      text: "Dictated sentence.",
      appAtStart: "Mail",
      helper,
      clipboard: createElectronClipboard(fake.api, strictMake),
      active: () => true,
    });

    expect(result).toEqual({ outcome: "pasted" });
    expect(helper.pastes).toBe(1);
    await vi.advanceTimersByTimeAsync(300);
    expect(fake.writtenItems).toHaveLength(1);
    expect(fake.writtenItems[0]?.[0]?.data).toEqual({ "text/plain": "kept text" });
  });

  it("still auto-pastes without clearing the clipboard when every format on an item is unreadable", async () => {
    const fake = makeFakeClipboard([
      {
        types: ["electron application/osclipboard;format=NSFilenamesPboardType"],
        getType: async () => {
          throw new Error("cannot read file promise");
        },
      },
    ]);
    const helper = new FakeHelper();
    helper.insertResult = "not_insertable";

    const result = await deliver({
      text: "Dictated sentence.",
      appAtStart: "Mail",
      helper,
      clipboard: createElectronClipboard(fake.api, fake.makeItem),
      active: () => true,
    });

    expect(result).toEqual({ outcome: "pasted" });
    expect(helper.pastes).toBe(1);
    await vi.advanceTimersByTimeAsync(300);
    expect(fake.cleared).toBe(0);
    expect(fake.writtenItems).toHaveLength(0);
  });

  it("clears the clipboard on restore when it was genuinely empty before pasting", async () => {
    const fake = makeFakeClipboard([]);
    const helper = new FakeHelper();
    helper.insertResult = "not_insertable";

    const result = await deliver({
      text: "Dictated sentence.",
      appAtStart: "Mail",
      helper,
      clipboard: createElectronClipboard(fake.api, fake.makeItem),
      active: () => true,
    });

    expect(result).toEqual({ outcome: "pasted" });
    await vi.advanceTimersByTimeAsync(300);
    expect(fake.cleared).toBe(1);
  });

  it("leaves the text on the clipboard without pasting when clipboard.read itself fails", async () => {
    const fake = makeFakeClipboard([]);
    fake.api.read = async () => {
      throw new Error("clipboard unavailable");
    };
    const helper = new FakeHelper();
    helper.insertResult = "not_insertable";

    const result = await deliver({
      text: "Dictated sentence.",
      appAtStart: "Mail",
      helper,
      clipboard: createElectronClipboard(fake.api, fake.makeItem),
      active: () => true,
    });

    expect(result).toEqual({ outcome: "left_on_clipboard", notice: "Copied. Press ⌘V." });
    expect(helper.pastes).toBe(0);
    expect(fake.text).toBe("Dictated sentence.");
  });
});
