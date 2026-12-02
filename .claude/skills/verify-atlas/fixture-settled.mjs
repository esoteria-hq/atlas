import { productivityFixture } from "./fixture-modes.mjs";

// Fixture-only source admission must finish before an empty task list means settled.
export async function fixtureSettled(state, rpc) {
  const sources = await rpc(state.enginePort, "source.list", {});
  if (sources.connections.some((source) => Number(source.pending ?? 0) > 0))
    return false;
  if (productivityFixture(state.fixture)) {
    const response = await fetch(
      `http://127.0.0.1:${state.enginePort}/verification/pending`,
      { headers: { Authorization: "Bearer dev" } },
    );
    if (!response.ok) throw new Error("Cannot read fixture source admission");
    const pending = await response.json();
    if (pending.connections || pending.observations) return false;
  }
  const tasks = await rpc(state.enginePort, "task.list", {});
  return tasks.tasks.every(
    (task) => !["ready", "running"].includes(task.status),
  );
}
