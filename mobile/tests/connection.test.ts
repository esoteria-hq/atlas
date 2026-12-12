import { test } from "node:test";
import assert from "node:assert/strict";
import {
  readInvite,
  exchange,
  cloudCode,
  callback,
  verifyServer,
  signOut,
} from "../src/connection";

const serverUrl = "https://work.example.org";
const ticket = "x".repeat(43);
const invite = (url = serverUrl, prefix = "atlas_pair1_") =>
  prefix +
  Buffer.from(
    JSON.stringify({ server_url: url, ticket, token: ticket }),
  ).toString("base64url");

test("a QR invitation must lead to a secure Atlas and never import a permanent key", () => {
  assert.deepEqual(readInvite(invite()), { serverUrl, ticket });
  for (const url of [
    "https://me:password@other.example",
    "http://example.org",
    "https://server.com?redir=/",
    "file:///tmp/other",
    "https://foo/#server",
  ])
    assert.throws(() => readInvite(invite(url)));
  assert.throws(() => readInvite(invite(serverUrl, "atlas1_")));
  assert.throws(() => readInvite("not an invitation"));
});

test("an expired or already used invitation cannot sign this device in", async () => {
  const api: typeof fetch = async (url, options) => {
    assert.equal(url, serverUrl + "/pairing/exchange");
    assert.deepEqual(JSON.parse(String(options?.body)), {
      ticket,
      name: "iPhone",
    });
    assert.equal(options?.redirect, "error");
    return new Response(null, { status: 401 });
  };
  await assert.rejects(exchange(readInvite(invite()), api), /new code/);
});

test("Cloud sign-in checks both state and the exact callback", () => {
  const state = "nonce";
  const result = callback + "?code=ok&state=" + state;
  assert.equal(cloudCode(result, state), "ok");
  for (const url of [
    result + "&state=other",
    result.replace("nonce", "wrong"),
    result.replace("callback", "other"),
    result.replace(":/", "://bad/"),
    result + "#extra",
  ])
    assert.throws(() => cloudCode(url, state));
});

test("a reachable host must be authenticated and compatible before the phone saves it", async () => {
  const credentials = { serverUrl, token: ticket };
  const api: typeof fetch = async (url) =>
    Response.json(
      String(url).endsWith("/health")
        ? { computer: "Studio", version: "1.0.0" }
        : { min_version: "0.0.1" },
    );
  assert.equal(await verifyServer(credentials, api), "Studio");
  await assert.rejects(
    verifyServer(credentials, async () => new Response(null, { status: 401 })),
    /access/,
  );
  await assert.rejects(
    verifyServer(credentials, async () =>
      Response.json({ version: "1.0.0", min_version: "999.0.0" }),
    ),
    /Update/,
  );
});

test("sign out only forgets a device when the server confirms the key is gone", async () => {
  const account = { serverUrl: "https://example.com", token: "phone-key" };
  for (const status of [401, 200])
    await signOut(account, async (url, options) => {
      assert.equal(url, account.serverUrl + "/account/sign-out");
      assert.equal(options?.method, "POST");
      assert.equal(
        new Headers(options?.headers).get("authorization"),
        "Bearer phone-key",
      );
      return Response.json({ signed_out: 1 }, { status });
    });
  for (const status of [200, 404, 503])
    await assert.rejects(
      signOut(account, async () =>
        Response.json({ signed_out: 0 }, { status }),
      ),
    );
});
