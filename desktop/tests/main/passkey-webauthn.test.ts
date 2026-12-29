import { describe, expect, it } from "vitest";
import { selectSecurityKey, type PasskeyPlace } from "../../src/main/passkey";

describe("selectSecurityKey bounded timeout and multi-account parsing", () => {
  it("returns no_key_timeout cleanly when helper hangs past timeoutMs", async () => {
    const hangingPlace: PasskeyPlace = {
      platform: "darwin",
      keyPath: "/tmp/test.key",
      deviceId: "dev-1",
      run: () => new Promise(() => {}),
    };
    const result = await selectSecurityKey(hangingPlace, "github.com", 40);
    expect(result).toEqual({ ok: false, status: "no_key_timeout" });
  });

  it("parses multi-account security key selection from helper output", async () => {
    const okPlace: PasskeyPlace = {
      platform: "darwin",
      keyPath: "/tmp/test.key",
      deviceId: "dev-1",
      run: async () =>
        JSON.stringify({
          ok: true,
          credential_id: "cred-2",
          accounts: [
            {
              credential_id: "cred-1",
              rp_id: "github.com",
              user_name: "alex@company.com",
              display_name: "Work",
              authenticator_label: "YubiKey 5C",
            },
            {
              credential_id: "cred-2",
              rp_id: "github.com",
              user_name: "alex@gmail.com",
              display_name: "Personal",
              authenticator_label: "YubiKey 5C",
            },
          ],
        }),
    };
    const result = await selectSecurityKey(okPlace, "github.com", 5000);
    expect(result).toEqual({
      ok: true,
      status: "selected",
      credentialId: "cred-2",
      accounts: [
        {
          credentialId: "cred-1",
          rpId: "github.com",
          userName: "alex@company.com",
          displayName: "Work",
          authenticatorLabel: "YubiKey 5C",
        },
        {
          credentialId: "cred-2",
          rpId: "github.com",
          userName: "alex@gmail.com",
          displayName: "Personal",
          authenticatorLabel: "YubiKey 5C",
        },
      ],
    });
  });

  it("maps passkey_unavailable from the helper to unavailable", async () => {
    const unavailablePlace: PasskeyPlace = {
      platform: "darwin",
      keyPath: "/tmp/test.key",
      deviceId: "dev-1",
      run: async () => JSON.stringify({ ok: false, error: "passkey_unavailable" }),
    };
    const result = await selectSecurityKey(unavailablePlace, "github.com", 5000);
    expect(result).toEqual({ ok: false, status: "unavailable" });
  });
});
