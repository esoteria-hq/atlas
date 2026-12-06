// Atlas on this computer that stopped as it started (an engine without the Vault key its
// profile's sealed sign-ins need, atlas/vault_key_needed.py) says why above every page while Atlas
// can't be reached, in the words it left, so the user reads the fix rather than only Reconnecting.
// Once Atlas answers again the words go.
import { act, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineStart, openMainWindow, signIn } from "./open-main-window";

const SAID =
  "The Vault key is missing. /home/dana/.atlas holds sign-ins or Vault items sealed with its" +
  " Vault key, and this engine has no ATLAS_VAULT_KEY, so each of them would fail. Put the" +
  " profile's key back, as a new key won't open them: add the line" +
  " ATLAS_VAULT_KEY=<the profile's key> to /home/dana/.atlas/keys.env. Then start Atlas again:" +
  " run systemctl --user restart atlas, or run the installer again.";

const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const why = () => screen.queryByRole("status", { name: "Atlas didn't start" });

afterEach(() => {
  signIn.verdict = "signed-in";
  engineStart.cantStart = null;
  vi.useRealTimers();
});

it("an engine that stopped as it started says why while Atlas can't be reached, and not once it answers", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  await openMainWindow({ engine });

  signIn.verdict = "unreachable";
  engine.refusing = true;
  await act(async () => engine.drop());
  await wait(2_000);
  expect(why()).not.toBeInTheDocument();

  engineStart.cantStart = SAID;
  await wait(19_000);
  expect(screen.getByRole("status", { name: "Offline" })).toBeInTheDocument();
  expect(why()).toHaveTextContent(SAID);

  engineStart.cantStart = null;
  signIn.verdict = "signed-in";
  engine.refusing = false;
  await wait(2_000);
  expect(why()).not.toBeInTheDocument();
});
