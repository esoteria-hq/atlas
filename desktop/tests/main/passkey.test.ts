// This computer's passkey through the helper's own process: made once at its place, the Touch ID
// prompt naming what the engine's challenge pays as main reads it from the challenge (never words
// the page sends), nothing signed that isn't a purchase challenge for this computer, and each
// helper answer turned into what the window can show.
import { describe, expect, it } from "vitest";
import { createPasskey, type PasskeyPlace, signChallenge } from "../../src/main/passkey";

const PUBLIC_KEY = "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE";

function challengeOf(fields: Record<string, unknown>): string {
  return Buffer.from(
    JSON.stringify({
      atlas: "Approve a purchase",
      card: "card-1",
      revision: 1,
      device: "this-mac",
      shop: "SaaStr",
      amount: "$399.00",
      method: "Ramp Agent Card (Software)",
      nonce: "n",
      ...fields,
    }),
  ).toString("base64");
}

/** A helper answering `answer` (its stdout), or exiting with usage (null), recording each ask. */
function place(answer: string | null, platform: NodeJS.Platform = "darwin") {
  const asked: string[][] = [];
  const here: PasskeyPlace = {
    platform,
    keyPath: "/home/.atlas/passkeys/this-mac.key",
    deviceId: "this-mac",
    run: async (args) => {
      asked.push(args);
      return answer;
    },
  };
  return { here, asked };
}

describe("this computer's passkey", () => {
  it("is made at its place, its public key for the engine", async () => {
    const { here, asked } = place(
      JSON.stringify({ ok: true, public_key: PUBLIC_KEY, algorithm: "es256" }),
    );

    await expect(createPasskey(here)).resolves.toEqual({
      ok: true,
      publicKey: PUBLIC_KEY,
      algorithm: "es256",
    });
    expect(asked).toEqual([["passkey-create", "/home/.atlas/passkeys/this-mac.key"]]);
  });

  it("signs a purchase challenge after Touch ID names what it pays", async () => {
    const { here, asked } = place(JSON.stringify({ ok: true, signature: "c2lnbmVk" }));
    const challenge = challengeOf({});

    await expect(signChallenge(here, challenge)).resolves.toEqual({
      ok: true,
      signature: "c2lnbmVk",
    });
    expect(asked).toEqual([
      [
        "passkey-sign",
        "/home/.atlas/passkeys/this-mac.key",
        challenge,
        "approve $399.00 for SaaStr, paid with Ramp Agent Card (Software)",
      ],
    ]);
  });

  it("says a credit spend in its own words", async () => {
    const { here, asked } = place(JSON.stringify({ ok: true, signature: "c2lnbmVk" }));

    await signChallenge(
      here,
      challengeOf({ shop: "Apollo", amount: "40 credits", method: "Your Apollo credits" }),
    );

    expect(asked[0]?.[3]).toBe("approve 40 credits for Apollo, paid with your Apollo credits");
  });

  it("pays nothing when the user cancels Touch ID", async () => {
    const { here } = place(JSON.stringify({ ok: false, error: "passkey_cancelled" }));

    await expect(signChallenge(here, challengeOf({}))).resolves.toEqual({
      ok: false,
      why: "cancelled",
    });
  });

  it.each([
    ["another computer's challenge", challengeOf({ device: "other-mac" })],
    ["something that isn't a purchase", challengeOf({ atlas: "Sign this" })],
    ["no amount", challengeOf({ amount: 399 })],
    ["not base64", "%%%"],
    ["not words at all", 42],
  ])("never asks the helper to sign %s", async (_name, challenge) => {
    const { here, asked } = place(JSON.stringify({ ok: true, signature: "c2lnbmVk" }));

    await expect(signChallenge(here, challenge)).resolves.toEqual({ ok: false, why: "failed" });
    expect(asked).toEqual([]);
  });

  it.each([
    ["passkey_unavailable", "unavailable"],
    ["no_passkey", "no_passkey"],
    ["passkey_failed", "failed"],
    ["something new", "failed"],
  ])("turns the helper's %s into %s", async (error, why) => {
    const { here } = place(JSON.stringify({ ok: false, error }));

    await expect(createPasskey(here)).resolves.toEqual({ ok: false, why });
  });

  it("can't be made by a helper without passkeys, or on Windows yet", async () => {
    await expect(createPasskey(place(null).here)).resolves.toEqual({
      ok: false,
      why: "unavailable",
    });
    const windows = place(JSON.stringify({ ok: true, public_key: PUBLIC_KEY, algorithm: "es256" }));
    await expect(createPasskey({ ...windows.here, platform: "win32" })).resolves.toEqual({
      ok: false,
      why: "unavailable",
    });
    expect(windows.asked).toEqual([]);
  });
});
