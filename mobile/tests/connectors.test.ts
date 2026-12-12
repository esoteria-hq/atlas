import { test } from "node:test";
import assert from "node:assert/strict";
import { authorizationURL, valuesFor } from "../src/connectors/settings";
test("the phone only opens the expected sign-in host for that provider", () => {
  const google = "https://accounts.google.com/o/oauth2/auth";
  assert.equal(authorizationURL("google", google, null), google);
  for (const url of [
    "https://accounts.google.com.example.com",
    "http://accounts.google.com",
    "https://u@accounts.google.com",
    "https://github.com/",
  ])
    assert.throws(() => authorizationURL("google", url, null));
  assert.throws(() =>
    authorizationURL("n8n", "https://other.example.com", "n8n.example.com"),
  );
});
test("private connector answers stay out of public settings", () => {
  const settings = [{ id: "secret", secret: true }, { id: "domain" }];
  assert.deepEqual(
    valuesFor(settings, {
      secret: "hidden",
      domain: "service",
      unrelated: "ignored",
    }),
    { settings: { domain: "service" }, secrets: { secret: "hidden" } },
  );
});
