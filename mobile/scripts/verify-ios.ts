import { spawnSync } from "node:child_process";
import { readFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
import { fixtureAddress, target } from "./driver";

const [udid, run] = process.argv.slice(2);
const orca = process.env.ORCA_CLI_COMMAND || "orca";
function command(executable: string, args: string[], verbose = false) {
  const result = spawnSync(executable, args, {
    encoding: "utf8",
    stdio: verbose ? "inherit" : "pipe",
    maxBuffer: 8 * 1024 * 1024,
  });
  if (result.status !== 0)
    throw new Error(
      executable +
        " " +
        args.slice(0, 2).join(" ") +
        " failed. Check Xcode, the simulator and Orca.",
    );
  return result.stdout;
}
function simulator(action: string, ...args: string[]) {
  const response = JSON.parse(
    command(orca, [
      "emulator",
      action,
      ...args,
      ...(action === "attach" ? [] : ["--device", udid]),
      "--environment",
      "local",
      "--json",
    ]),
  );
  if (!response.ok) throw new Error("Orca could not " + action);
  return response.result;
}
async function control(label: string, tap = false) {
  const deadline = Date.now() + 25000;
  do {
    const point = target(simulator("ax"), label);
    if (point) {
      if (tap) simulator("tap", ...point.map(String));
      await wait(450);
      return;
    }
    await wait(400);
  } while (Date.now() < deadline);
  throw new Error("Could not find " + label + " on this simulator.");
}
async function verify() {
  if (process.platform !== "darwin")
    throw new Error("A Mac with Xcode and an iOS Simulator is required.");
  if (!/^[a-f0-9-]{36}$/i.test(udid) || !/^\d+(?:-\d+)+$/.test(run))
    throw new Error(
      "Use npm run verify:ios -- <simulator UDID> <verify run ID>.",
    );
  const root = resolve("../.verify", run);
  const base = fixtureAddress(
    JSON.parse(readFileSync(resolve(root, "state.json"), "utf8")),
  );
  const output = resolve(root, "evidence/iphone-native");
  const snap = (name: string) =>
    command("xcrun", [
      "simctl",
      "io",
      udid,
      "screenshot",
      resolve(output, name + ".png"),
    ]);
  const api = async (path: string, body?: object) => {
    const response = await fetch(base + "/pairing/" + path, {
      method: body ? "POST" : "GET",
      headers: {
        Authorization: "Bearer dev",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
      redirect: "error",
      signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw new Error("The test engine did not accept " + path);
    return response.json();
  };
  const devices = async () =>
    (await api("devices")).devices.map((d: { id: string }) => d.id) as string[];
  const before = await devices();
  mkdirSync(output, { recursive: true });
  simulator("attach", udid);
  try {
    command("xcrun", ["simctl", "bootstatus", udid, "-b"]);
    if (
      spawnSync(
        "xcrun",
        ["simctl", "get_app_container", udid, "ai.esoteria.atlas"],
        { stdio: "ignore" },
      ).status === 0
    )
      throw new Error(
        "Use a fresh dedicated simulator without an existing Atlas installation.",
      );
    command(
      "npm",
      ["run", "ios", "--", "--device", udid, "--configuration", "Release"],
      true,
    );
    await control("Connect your own Atlas");
    snap("welcome");
    await control("Connect your own Atlas", true);
    await control("Connect code", true);
    const { code } = await api("tickets", { server_url: base });
    if (!/^atlas_pair1_[\w-]+$/.test(code)) throw new Error("No Connect code.");
    simulator("type", code);
    await control("Continue", true);
    await control("Connect", true);
    await control("Your Atlas");
    const added = (await devices()).filter((id) => !before.includes(id));
    if (added.length !== 1) throw new Error("Expected one new paired device.");
    snap("home");
    for (const tab of ["Needs you", "Work", "Chats", "More", "Home"]) {
      await control(tab, true);
      snap(tab.toLowerCase().replace(" ", "-") + "-tab");
    }
    await control("Your Atlas", true);
    await control("Sign out", true);
    await control("Sign out this iPhone", true);
    await control("Connect your own Atlas");
    if ((await devices()).includes(added[0]))
      throw new Error("Device survived sign-out.");
    snap("signed-out");
    console.log("Pairing and sign-out verified. Screenshots in", output);
  } finally {
    simulator("kill");
  }
}
verify().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
