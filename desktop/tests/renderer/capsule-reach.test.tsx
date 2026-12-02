// A card while Atlas is out of reach (FIX-SPEC-PILL-2 P-R202): its keys wait in place as the
// window's main keys do, nothing is invited, and its line and live words say why.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { spokenFor } from "../../src/renderer/app/capsule/Capsule";
import type { Shown } from "../../src/renderer/app/capsule/stage";
import { drafted, openCapsule } from "./capsule-harness";

describe("a card while Atlas is out of reach (P-R202)", () => {
  it("its keys wait in place, nothing is invited, and its line and live words say why", async () => {
    const capsule = openCapsule();
    capsule.view(drafted({ unreached: true, outcome: "Atlas can't be reached." }));

    const notNow = screen.getByRole("button", { name: "Not now" });
    const yes = screen.getByRole("button", { name: "Book" });
    expect(notNow).toBeDisabled();
    expect(yes).toBeDisabled();
    expect(document.querySelector("[data-invite]")).toBeNull();
    expect(screen.getByText("Atlas can't be reached.")).toBeInTheDocument();
    expect(spokenFor(drafted({ unreached: true }) as Shown)).toBe(
      "Invite priya@acme.com: Thursday 3pm. Atlas can't be reached.",
    );
    await capsule.user.click(yes);
    expect(capsule.pressed()).toEqual([]);
  });
});
