// Named controls for isolated verification fixtures; no production accounts or model calls.
import { fixtureSettled } from "./fixture-settled.mjs";
import { fixtureWaitMs } from "./fixture-modes.mjs";

export async function settleFixture({ state, rpc, waitFor, fail }) {
  await waitFor(
    "fixture tasks to settle",
    () => fixtureSettled(state, rpc),
    fixtureWaitMs(state.fixture),
  );
  const tasks = await rpc(state.enginePort, "task.list", {});
  if (tasks.tasks.some((task) => task.status === "failed"))
    fail("a fixture task failed; capture evidence and doctor before retrying");
  console.log(
    JSON.stringify(
      tasks.tasks.map((task) => ({ id: task.id, status: task.status })),
      null,
      2,
    ),
  );
}

export async function discoveryFixture({ state, args, rpc, token, fail }) {
  if (args[0] === "connect") {
    const begun = await rpc(state.enginePort, "connection.start", {
      provider: "google",
    });
    const signIn = new URL(begun.url);
    const query = new URLSearchParams({
      state: signIn.searchParams.get("state"),
      code: "verification-discovery-code",
    });
    const returned = await fetch(
      `http://127.0.0.1:${state.enginePort}/oauth/callback?${query}`,
    );
    if (!returned.ok) fail("fixture mail connection failed");
    console.log(
      state.fixture === "rolodex"
        ? "Connected the throwaway mailbox; the Rolodex's first fill reads it."
        : "Connected the throwaway mailbox; discovery is held for the progress proof.",
    );
  } else {
    const response = await fetch(
      `http://127.0.0.1:${state.enginePort}/verification/scenario`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ scenario: args[0] }),
      },
    );
    if (!response.ok) fail("first-discovery fixture control failed");
    console.log(JSON.stringify(await response.json()));
  }
}

// A fixture whose controls are its engine's named scenarios (`fixture <scenario>`).
export async function scenarioFixture({ state, args, token, fail }) {
  const response = await fetch(
    `http://127.0.0.1:${state.enginePort}/verification/scenario`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ scenario: args.join(" ") }),
    },
  );
  const answer = await response.json();
  if (!response.ok)
    fail(`${state.fixture} fixture control failed: ${answer.error ?? response.status}`);
  console.log(JSON.stringify(answer));
}

// The fixtures whose controls are their own: first-discovery's, or the named scenarios of
// live-crm, live-briefs, live-suggestions, two-macs, rolodex (whose `connect` is
// first-discovery's), switched-off-computer (`wake [seconds]`) and hosted-mcp (`sign-out`,
// `sign-in`, `change-tool`).
const NAMED = new Set([
  "first-discovery",
  "hosted-mcp",
  "live-crm",
  "live-briefs",
  "live-suggestions",
  "two-macs",
  "rolodex",
  "switched-off-computer",
]);

// Runs the control of a fixture that has its own; false for any other fixture.
export async function namedFixture(given) {
  const { fixture } = given.state;
  if (!NAMED.has(fixture)) return false;
  if (fixture === "first-discovery" || (fixture === "rolodex" && given.args[0] === "connect"))
    await discoveryFixture(given);
  else await scenarioFixture(given);
  return true;
}

// What `fixture <scenario> [<json>]` posts to the fixture's `/verification/scenario`: the
// scenario and its JSON's fields; `fixture computer <action>` names its action in a word
// (sleep, idle, or state when none is given).
export function scenarioBody([scenario, given]) {
  if (scenario === "computer") return { scenario, action: given ?? "state" };
  return { scenario, ...JSON.parse(given ?? "{}") };
}
