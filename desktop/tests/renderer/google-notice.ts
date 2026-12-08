// Connect Google's notice in the tests that sign in: its Agree, the one key that starts the
// sign-in, pressed once the notice names the AI.
import { waitFor, within } from "@testing-library/react";
import type userEvent from "@testing-library/user-event";
import { expect } from "vitest";

export const AGREE_GOOGLE = "Agree and continue to Google";

export async function agreeToGoogle(
  user: ReturnType<typeof userEvent.setup>,
  drawer: HTMLElement,
): Promise<void> {
  const agree = await within(drawer).findByRole("button", { name: AGREE_GOOGLE });
  await waitFor(() => expect(agree).toBeEnabled());
  await user.click(agree);
}
