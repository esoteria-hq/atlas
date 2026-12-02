// A half-written routine is kept per Profile and routine, under a key only its owner builds, so
// clearing one can't wipe what another owner keeps.
import { act, renderHook } from "@testing-library/react";
import { expect, it } from "vitest";
import { clearSetupDraft, useSetupDraft } from "../../src/renderer/store/routine-setup-drafts";

const typed = (profile: string) => {
  const { result, unmount } = renderHook(() => useSetupDraft(undefined, profile));
  return { result, unmount };
};

it("clears a routine's own setup and nothing another owner keeps", () => {
  localStorage.setItem("atlas.rail.folded", "1");
  const first = typed("profile-a");
  act(() => first.result.current.setText("Every Monday at 8, list deals that went quiet"));
  first.unmount();

  // @ts-expect-error A key from elsewhere is not a routine's setup.
  clearSetupDraft("atlas.rail.folded");
  clearSetupDraft("atlas.rail.folded", null);
  expect(localStorage.getItem("atlas.rail.folded")).toBe("1");
  expect(typed("profile-a").result.current.text).toBe(
    "Every Monday at 8, list deals that went quiet",
  );

  clearSetupDraft("profile-a", null);
  expect(typed("profile-a").result.current.text).toBe("");
  expect(localStorage.getItem("atlas.rail.folded")).toBe("1");
});
