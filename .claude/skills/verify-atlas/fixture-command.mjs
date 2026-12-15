// `fixture`: what a run started with `up --fixture` is told to do: settle, write the engine's
// evidence, a named control, or the productivity fixture's connect and scenarios.
import { writeFileSync } from "node:fs";
import { relative } from "node:path";
import {
  namedFixture,
  scenarioBody,
  settleFixture,
} from "./fixture-controls.mjs";
import { fixtureSettled } from "./fixture-settled.mjs";
import { fixtureWaitMs, productivityFixture } from "./fixture-modes.mjs";

export async function fixtureCommand({
  state,
  args,
  rpc,
  waitFor,
  fail,
  evidencePath,
  token,
  repo,
}) {
  if (!state.fixture)
    fail("fixture controls require up --fixture with a supported fixture");
  if (args[0] === "settle") {
    await settleFixture({ state, rpc, waitFor, fail });
    return;
  }
  if (args[0] === "evidence") {
    const response = await fetch(
      `http://127.0.0.1:${state.enginePort}/verification/evidence`,
      { headers: { Authorization: `Bearer ${token}` } },
    );
    const file = evidencePath(
      state,
      args[1] ?? `${state.fixture}/engine`,
      ".json",
    );
    writeFileSync(file, JSON.stringify(await response.json(), null, 2));
    console.log(relative(repo, file));
    return;
  }

  if (state.fixture === "coding-jobs") {
    if (args[0] !== "coding-job" || !args[1])
      fail(
        "coding-jobs fixture takes `fixture coding-job <seed-running|seed-diff|seed-auth-expired|advance|state|connect> [<json>]`, `fixture evidence`, or `fixture settle`",
      );
    const action = args[1];
    const body = args[2] ? JSON.parse(args[2]) : {};
    const response = await fetch(
      `http://127.0.0.1:${state.enginePort}/_fixture/coding-job/${encodeURIComponent(action)}`,
      action === "state"
        ? { headers: { Authorization: `Bearer ${token}` } }
        : {
            method: "POST",
            headers: {
              Authorization: `Bearer ${token}`,
              "Content-Type": "application/json",
            },
            body: JSON.stringify(body),
          },
    );
    const answer = await response.json();
    if (!response.ok)
      fail(`coding-jobs fixture control failed: ${answer.error ?? response.status}`);
    console.log(JSON.stringify(answer, null, 2));
    return;
  }

  if (await namedFixture({ state, args, rpc, token: token, fail })) return;
  if (!productivityFixture(state.fixture))
    fail(`the ${state.fixture} fixture has only evidence and settle`);
  if (args[0] === "connect") {
    for (const provider of ["linear", "google"]) {
      const begun = await rpc(state.enginePort, "connection.start", {
        provider,
      });
      const signIn = new URL(begun.url);
      const query = new URLSearchParams({
        state: signIn.searchParams.get("state"),
        code: provider === "google" ? "verification-google-code" : "code",
      });
      const returned = await fetch(
        `http://127.0.0.1:${state.enginePort}/oauth/callback?${query}`,
      );
      if (!returned.ok)
        fail(`${provider} fixture sign-in failed: ${returned.status}`);
    }
    const accounts = await rpc(state.enginePort, "connection.list", {});
    const connection = accounts.connections.find(
      (account) => account.provider === "linear",
    );
    const bound = await fetch(
      `http://127.0.0.1:${state.enginePort}/verification/scenario`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          scenario: "bind",
          connection_id: connection.id,
        }),
      },
    );
    if (!bound.ok) fail("fixture binding failed");
    await waitFor(
      "initial connection assessments",
      () => fixtureSettled(state, rpc),
      fixtureWaitMs(state.fixture),
    );
    console.log(JSON.stringify(accounts, null, 2));
    return;
  }
  const response = await fetch(
    `http://127.0.0.1:${state.enginePort}/verification/scenario`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(scenarioBody(args)),
    },
  );
  const setup = await response.json();
  if (!response.ok) fail(JSON.stringify(setup));
  if (setup.slack) {
    const event = await fetch(
      `http://127.0.0.1:${state.enginePort}/events/slack/${setup.route}`,
      {
        method: "POST",
        body: setup.raw,
        headers: {
          "x-slack-request-timestamp": setup.timestamp,
          "x-slack-signature": setup.signature,
          "content-type": "application/json",
        },
      },
    );
    console.log(
      JSON.stringify({ status: event.status, message: setup.message }),
    );
  } else if (setup.code) {
    const begun = await rpc(state.enginePort, "connection.start", {
      provider: "slack",
    });
    const signIn = new URL(begun.url);
    const query = new URLSearchParams({
      state: signIn.searchParams.get("state"),
      code: setup.code,
    });
    const returned = await fetch(
      `http://127.0.0.1:${state.enginePort}/oauth/callback?${query}`,
    );
    if (!returned.ok) fail(`slack fixture sign-in failed: ${returned.status}`);
    console.log(JSON.stringify({ signed_in: "slack" }));
  } else if (setup.raw) {
    const event = await fetch(
      `http://127.0.0.1:${state.enginePort}/events/linear/${setup.route}`,
      {
        method: "POST",
        body: setup.raw,
        headers: {
          "Linear-Signature": setup.signature,
          "Linear-Delivery": setup.delivery,
        },
      },
    );
    console.log(
      JSON.stringify({ status: event.status, receipt: await event.json() }),
    );
  } else console.log(JSON.stringify(setup));
}
