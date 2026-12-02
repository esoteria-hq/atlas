// R107: no unread dot on the folded rail. Unread is weight, as on rows: the Chats mark goes to
// ink at the heavier stroke while a chat is unread, and `Chats, 1 unread` stays its name.
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { SessionListEntry } from "../../src/contract/generated";
import { FoldedChats } from "../../src/renderer/app/session/RailSessions";

const entry = { id: "acme", title: "Acme renewal" } as unknown as SessionListEntry;

describe("the folded rail's Chats mark", () => {
  it.each([true, false])(
    "draws no dot (unread %s); unread is ink at the heavier stroke",
    (fresh) => {
      render(
        <nav>
          <FoldedChats
            rows={[entry]}
            here={null}
            freshOf={() => fresh}
            waitsOf={() => false}
            onNew={vi.fn()}
            onOpen={vi.fn()}
          />
        </nav>,
      );
      const mark = screen.getByRole("button", { name: fresh ? "Chats, 1 unread" : "Chats" });
      expect(mark.querySelector(".rounded-full")).toBeNull();
      const svg = mark.querySelector("svg");
      if (fresh) expect(svg).toHaveClass("text-ink", "[stroke-width:2.25]");
      else expect(svg).not.toHaveClass("[stroke-width:2.25]");
    },
  );
});
