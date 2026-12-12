// Which screen onboarding shows, from what it read: Connect your mail and calendar offers a
// provider by the tile its Connect starts from, the provider's own, so a row is never offered
// whose Connect would ask for the user's own app first; a provider already connected shows as
// Connected however it was connected.
import { describe, expect, it } from "vitest";
import type { Connector, OwnClientApp } from "../../src/renderer/api/connectors";
import { onboardingPageProgress, onboardingStep } from "../../src/renderer/app/onboarding/steps";

const ESOTERIAS_APP: OwnClientApp = {
  kind: "client",
  console: "https://console.cloud.google.com/auth/clients",
  steps: [],
  returnAddress: "http://localhost:8700/oauth/callback",
  scopes: [],
  optionalScopes: [],
  clientId: null,
  builtIn: true,
};

/** A Google tile whose Connect signs in through `ownApp`. */
function googleTile(id: string, ownApp: OwnClientApp): Connector {
  return {
    id,
    ...(id !== "google" && { identity: { connector: "google" } }),
    name: "Google",
    monogram: "GO",
    shelf: "mail",
    what: "Gmail and Google Calendar",
    reads: "Gmail, Calendar",
    status: "off",
    connect: { kind: "signIn", provider: "Google", ownApp },
  };
}

const step = (connectors: Connector[]) =>
  onboardingStep({ selfHosted: true, model: null, connectors, pastMail: false });

describe("Connect your mail and calendar", () => {
  it("offers Google when its own tile signs in through Esoteria's app at one press", () => {
    expect(step([googleTile("google", ESOTERIAS_APP)])).toEqual({
      kind: "connect-mail",
      offers: [{ provider: "google", connected: false }],
    });
  });

  it("isn't offered when only another Google tile signs in at one press, not the one Connect starts from", () => {
    const ownAppFirst = { ...ESOTERIAS_APP, builtIn: false };

    expect(
      step([googleTile("google", ownAppFirst), googleTile("google-other", ESOTERIAS_APP)]),
    ).toEqual({ kind: "permissions" });
  });

  it("shows Google connected through the user's own app as Connected where no tile signs in at one press", () => {
    const connected: Connector = {
      ...googleTile("google", { ...ESOTERIAS_APP, builtIn: false, clientId: "users-own-client" }),
      status: "on",
      identity: { account: "ada@example.com" },
    };

    expect(step([connected])).toEqual({
      kind: "connect-mail",
      offers: [{ provider: "google", connected: true, account: "ada@example.com" }],
    });
  });

  it("on Atlas Cloud Web, offers Google when the server signs in with no ownApp", () => {
    const hostedGoogle: Connector = {
      id: "google",
      name: "Google",
      monogram: "GO",
      shelf: "mail",
      what: "Gmail and Google Calendar",
      reads: "Gmail, Calendar",
      status: "off",
      connect: { kind: "signIn", provider: "Google" },
    };

    expect(
      onboardingStep({
        selfHosted: false,
        onWeb: true,
        model: null,
        connectors: [hostedGoogle],
        pastMail: false,
      }),
    ).toEqual({
      kind: "connect-mail",
      offers: [{ provider: "google", connected: false }],
    });
  });

  it("tracks multi-page onboarding progress across Choose AI, Mail, and Permissions", () => {
    expect(
      onboardingPageProgress({
        current: "choose-ai",
        sawChooseAi: true,
        sawMail: false,
        hasMail: true,
        hasPermissions: true,
      }),
    ).toEqual({ step: 1, total: 3 });

    expect(
      onboardingPageProgress({
        current: "connect-mail",
        sawChooseAi: true,
        sawMail: true,
        hasMail: true,
        hasPermissions: true,
      }),
    ).toEqual({ step: 2, total: 3 });

    expect(
      onboardingPageProgress({
        current: "permissions",
        sawChooseAi: true,
        sawMail: true,
        hasMail: true,
        hasPermissions: true,
      }),
    ).toEqual({ step: 3, total: 3 });

    expect(
      onboardingPageProgress({
        current: "permissions",
        sawChooseAi: false,
        sawMail: false,
        hasMail: false,
        hasPermissions: true,
      }),
    ).toEqual({ step: 1, total: 1 });
  });
});
