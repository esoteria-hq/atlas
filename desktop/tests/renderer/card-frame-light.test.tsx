// A card's sheet and the light: what moves the light to it, and what ⌘Return presses while it is
// lit.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CardFoot, CardFrame, CardMainKey } from "../../src/renderer/components/card-frame";
import { Button } from "../../src/renderer/components/ui/button";
import { $target } from "../../src/renderer/store/voice";

function drawCard({
  lit = true,
  presses = true,
  disabled = false,
}: { lit?: boolean; presses?: boolean; disabled?: boolean } = {}) {
  const yes = vi.fn();
  const no = vi.fn();
  render(
    <CardFrame id="card-post" label="Post in #deals" lit={lit} presses={presses} aimable>
      <p>Acme pilot update.</p>
      <CardFoot>
        <Button size="sm" variant="ghost" onClick={no}>
          Discard
        </Button>
        <CardMainKey disabled={disabled} onClick={yes}>
          Post
        </CardMainKey>
      </CardFoot>
    </CardFrame>,
  );
  const card = screen.getByRole("region", { name: "Post in #deals" });
  const commandReturn = (repeat = false) =>
    fireEvent.keyDown(screen.getByText("Acme pilot update."), {
      key: "Enter",
      metaKey: true,
      repeat,
    });
  return { card, yes, no, commandReturn };
}

describe("⌘Return in a card", () => {
  it("lit, presses its main key once, as a click does", () => {
    const { yes, commandReturn } = drawCard();
    commandReturn();
    expect(yes).toHaveBeenCalledTimes(1);
  });

  it("presses nothing on a held chord's repeats", () => {
    const { yes, commandReturn } = drawCard();
    commandReturn(true);
    commandReturn(true);
    expect(yes).not.toHaveBeenCalled();
  });

  it("presses nothing while the main key is disabled", () => {
    const { yes, commandReturn } = drawCard({ disabled: true });
    commandReturn();
    expect(yes).not.toHaveBeenCalled();
  });

  it("presses nothing on an unlit card", () => {
    const { yes, commandReturn } = drawCard({ lit: false });
    commandReturn();
    expect(yes).not.toHaveBeenCalled();
  });

  it("presses nothing on a card that takes no ⌘Return, as a card group", () => {
    const { yes, commandReturn } = drawCard({ presses: false });
    commandReturn();
    expect(yes).not.toHaveBeenCalled();
  });
});

describe("the light and a card", () => {
  it("a pointer over it moves nothing; focus moves the light to it", () => {
    const { card } = drawCard({ lit: false });
    const frame = card.closest<HTMLElement>("[data-card]") ?? card;
    fireEvent.pointerOver(frame);
    fireEvent.pointerEnter(frame);
    fireEvent.pointerMove(frame);
    expect($target.get()).toBeNull();

    fireEvent.focus(screen.getByRole("button", { name: "Discard" }));
    expect($target.get()).toBe("card-post");
  });

  it("a press on its body moves the light to it", () => {
    drawCard({ lit: false });
    fireEvent.pointerDown(screen.getByText("Acme pilot update."));
    expect($target.get()).toBe("card-post");
  });

  it("a press on one of its keys moves no light and acts as a click", () => {
    const { no } = drawCard({ lit: false });
    const discard = screen.getByRole("button", { name: "Discard" });
    fireEvent.pointerDown(discard);
    expect($target.get()).toBeNull();
    fireEvent.click(discard);
    expect(no).toHaveBeenCalledTimes(1);
  });
});
