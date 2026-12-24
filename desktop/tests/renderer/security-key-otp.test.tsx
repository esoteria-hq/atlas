// YubiKey / hardware security key OTP press guard in Composer.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { isSecurityKeyOtp } from "../../src/renderer/app/session/security-key-otp";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openFromRail, openSessionPage } from "./open-session";

const SAMPLE_OTP = "ccccccccccccbcdefghijklnrtuvbcdefghijklnrtuv";

describe("isSecurityKeyOtp", () => {
  it("matches valid 44-character ModHex strings with optional surrounding whitespace", () => {
    expect(isSecurityKeyOtp(SAMPLE_OTP)).toBe(true);
    expect(isSecurityKeyOtp(`  ${SAMPLE_OTP.toUpperCase()}\n`)).toBe(true);
  });

  it("rejects wrong lengths, non-ModHex letters, digits, and multi-word messages", () => {
    expect(isSecurityKeyOtp("")).toBe(false);
    expect(isSecurityKeyOtp(SAMPLE_OTP.slice(0, 43))).toBe(false);
    expect(isSecurityKeyOtp(`${SAMPLE_OTP}c`)).toBe(false);
    expect(isSecurityKeyOtp(`a${SAMPLE_OTP.slice(1)}`)).toBe(false);
    expect(isSecurityKeyOtp(`1${SAMPLE_OTP.slice(1)}`)).toBe(false);
    expect(isSecurityKeyOtp(`${SAMPLE_OTP} hello`)).toBe(false);
  });
});

describe("Composer security key press guard", () => {
  it("intercepts an OTP send, focuses Don't send so Enter cancels, and closes on Escape", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);

    await user.type(messageBox(), `${SAMPLE_OTP}{Enter}`);

    const dialog = await screen.findByRole("dialog", { name: "Looks like a security key press" });
    expect(
      within(dialog).getByText(
        "This message looks like a one-time code from a hardware security key.",
      ),
    ).toBeVisible();
    const dontSend = within(dialog).getByRole("button", { name: "Don't send" });
    expect(dontSend).toHaveFocus();
    expect(engine.paramsSent("prompt.submit")).toEqual([]);

    // Pressing Enter while Don't send is focused cancels without sending.
    await user.keyboard("{Enter}");
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Looks like a security key press" }),
      ).not.toBeInTheDocument(),
    );
    expect(engine.paramsSent("prompt.submit")).toEqual([]);
    expect(messageBox()).toHaveValue(SAMPLE_OTP);

    // Re-trigger and press Escape to cancel without sending.
    await user.click(messageBox());
    await user.keyboard("{Enter}");
    await screen.findByRole("dialog", { name: "Looks like a security key press" });
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Looks like a security key press" }),
      ).not.toBeInTheDocument(),
    );
    expect(engine.paramsSent("prompt.submit")).toEqual([]);
  });

  it("sends the message normally when the user clicks Send anyway", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);

    await user.type(messageBox(), `${SAMPLE_OTP}{Enter}`);
    const dialog = await screen.findByRole("dialog", { name: "Looks like a security key press" });
    await user.click(within(dialog).getByRole("button", { name: "Send anyway" }));

    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Looks like a security key press" }),
      ).not.toBeInTheDocument(),
    );
    const run = await engine.nextRun();
    expect(run.prompt).toBe(SAMPLE_OTP);
    expect(messageBox()).toHaveValue("");
    await engineDoes(() => run.complete("Got it."));
  });

  it("does not intercept when files are attached to the message", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);

    const input = document.querySelector<HTMLInputElement>('input[type="file"]');
    if (!input) throw new Error("expected file input in composer");
    const file = new File(["hello"], "note.txt", { type: "text/plain" });
    fireEvent.change(input, { target: { files: [file] } });

    await user.type(messageBox(), `${SAMPLE_OTP}{Enter}`);

    expect(
      screen.queryByRole("dialog", { name: "Looks like a security key press" }),
    ).not.toBeInTheDocument();
    const run = await engine.nextRun();
    expect(run.prompt).toBe(SAMPLE_OTP);
    await engineDoes(() => run.complete("Read the file."));
  });

  it("intercepts an OTP send inside an active session Composer as well", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "chat-1",
      [
        ["rep", "Hello"],
        ["atlas", "Hi there."],
      ],
      "Security test",
    );
    const { user, messageBox } = await openSessionPage(engine);
    await openFromRail("Security test");
    await waitFor(() => expect(messageBox()).toHaveAccessibleName("Message Atlas"));

    await user.type(messageBox(), `${SAMPLE_OTP}{Enter}`);
    const dialog = await screen.findByRole("dialog", { name: "Looks like a security key press" });
    expect(within(dialog).getByRole("button", { name: "Don't send" })).toHaveFocus();

    await user.click(within(dialog).getByRole("button", { name: "Send anyway" }));
    const run = await engine.nextRun();
    expect(run.prompt).toBe(SAMPLE_OTP);
    await engineDoes(() => run.complete("Received."));
  });
});
