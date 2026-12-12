import { spawnSync } from "node:child_process";
import { readFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
import { deepStrictEqual } from "node:assert";
import type {
  RpcMethods,
  ReplyRating,
} from "../../desktop/src/contract/generated";
import {
  answerText,
  completed,
  fixtureAddress,
  promptText,
  registered,
  tabs,
  target,
} from "./driver";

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
async function control(
  label: string,
  tap: boolean | "latest" | "caption" = false,
  below?: string,
) {
  const deadline = Date.now() + 25000;
  do {
    const tree = simulator("ax");
    const point = target(tree, label, typeof tap === "string" ? tap : "first");
    const anchor = below && target(tree, below);
    if (point && (!below || (anchor && point[1] > anchor[1]))) {
      if (tap && tap !== "caption") simulator("tap", ...point.map(String));
      await wait(450);
      return;
    }
    await wait(400);
  } while (Date.now() < deadline);
  throw new Error("Could not find " + label + " on this simulator.");
}
const bundle = "ai.esoteria.atlas";
const atlas = resolve("../.claude/skills/verify-atlas/atlas-verify.mjs");
function fixture(...args: string[]) {
  return command(process.execPath, [atlas, ...args, "--run", run]);
}

function rpc<
  M extends
    | "session.list"
    | "session.history"
    | "approval.list"
    | "reply.rate"
    | "session.rename"
    | "session.delete",
>(method: M, params: RpcMethods[M]["params"]): RpcMethods[M]["result"] {
  return JSON.parse(fixture("rpc", method, JSON.stringify(params)));
}
const sessions = () =>
  rpc("session.list", { limit: 200 }).sessions.map((s) => s.id);
const relaunch = () => {
  command("xcrun", ["simctl", "terminate", udid, bundle]);
  command("xcrun", ["simctl", "launch", udid, bundle]);
};

async function verify() {
  if (process.platform !== "darwin")
    throw new Error("A Mac with Xcode and an iOS Simulator is required.");
  if (
    !/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(udid) ||
    !/^\d+(?:-\d+)+$/.test(run)
  )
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
  const waiting = rpc("approval.list", {}).cards;
  const asideCount = rpc("approval.list", { set_aside: true }).cards.length;
  if (!waiting.length || waiting[0].kind !== "email.send")
    throw new Error(
      "Seed the throwaway fixture before starting the phone drive.",
    );
  const original = sessions();
  fixture("fixture", "cards");
  mkdirSync(output, { recursive: true });
  simulator("attach", udid);
  try {
    command("xcrun", ["simctl", "bootstatus", udid, "-b"]);
    if (
      spawnSync("xcrun", ["simctl", "get_app_container", udid, bundle], {
        stdio: "ignore",
      }).status === 0
    )
      throw new Error(
        "Use a fresh dedicated simulator without an existing Atlas installation.",
      );
    command(
      "npm",
      [
        "run",
        "ios",
        "--",
        "--device",
        udid,
        "--configuration",
        "Release",
        "--no-bundler",
      ],
      true,
    );
    await control("Connect your own Atlas");
    snap("welcome");
    await control("Connect your own Atlas", true);
    await control("Connect code", true);
    snap("connect-code-empty");
    const { code } = await api("tickets", { server_url: base });
    if (!/^atlas_pair1_[\w-]+$/.test(code)) throw new Error("No Connect code.");
    simulator("type", code + "\n");
    await control("Connect to this Atlas?");
    snap("confirm-server");
    await control("Connect", true);
    await control("Your Atlas");
    const connected = await devices();
    registered(before, connected);
    snap("home");
    for (const [tab, marker] of tabs) {
      await control(tab, true);
      await control(marker);
      snap(tab.toLowerCase().replace(" ", "-") + "-tab");
      if (tab === "More") {
        await control("Settings", true);
        await control("Appearance, System", true);
        await control("Obsidian");
        snap("appearance");
        await control("Obsidian", true);
        await control("Appearance, Obsidian");
        snap("obsidian");
        relaunch();
        await control("More", true);
        await control("Settings", true);
        await control("Appearance, Obsidian", true);
        await control("System", true);
        await control("Appearance, System");
        snap("settings");
        await control("Back", true);
      }
      if (tab === "Needs you") {
        await control("Review email", true);
        await control("Review");
        await control(waiting[0].heading || waiting[0].summary);
        snap("review");
        await control("Back", true);
        await control("Not now", true);
        await control("Set aside", true);
        await control("Set aside · " + (asideCount + 1));
        const aside = rpc("approval.list", { set_aside: true }).cards;
        if (
          !aside.some((c) => c.id === waiting[0].id) ||
          rpc("approval.list", {}).cards.some((c) => c.id === waiting[0].id)
        )
          throw new Error("The reviewed card did not move to Set aside.");
        snap("set-aside");
      }
    }
    await control("Message Atlas", true);
    simulator("type", promptText);
    await control("Send");
    snap("focused-draft");
    relaunch();
    await control("Search Atlas");
    await control("Send");
    deepStrictEqual((await devices()).sort(), connected.sort());
    deepStrictEqual(sessions(), original);
    snap("restored-draft");
    await control("Send", true);
    await control("Current");
    snap("question");
    await control("Current", true);
    await control(answerText);
    const created = sessions().filter((id) => !original.includes(id));
    if (created.length !== 1) throw new Error("Expected one new chat.");
    const history = () =>
      rpc("session.history", { session_id: created[0] }).messages;
    async function checkConversation(rating: ReplyRating | null) {
      const deadline = Date.now() + 10000;
      do {
        const messages = history();
        if (completed(messages, rating)) return messages;
        await wait(300);
      } while (Date.now() < deadline);
      throw new Error(
        "Expected two complete turns and final reply rating " + rating,
      );
    }
    await checkConversation(null);
    snap("answered");
    await control("Helpful", "latest", answerText);
    await checkConversation("up");
    await control(answerText);
    snap("helpful");
    await control("Not helpful", "latest", answerText);
    const rated = await checkConversation("down");
    await control(answerText);
    snap("not-helpful");
    await control("Edit message", "latest");
    await control("Replace and send");
    snap("edit-message");
    await control("Cancel", true);
    await control("Current");
    deepStrictEqual(history(), rated);
    snap("edit-cancelled");
    const session_id = created[0];
    for (const rating of ["up", "down"] as const) {
      rpc("reply.rate", { session_id, message_id: rated[2].id, rating });
      await control(
        rating === "up" ? "Helpful" : "Not helpful",
        "caption",
        answerText,
      );
      await checkConversation(rating);
      snap("remote-" + rating);
    }
    const title = "Renewal on Mac";
    rpc("session.rename", { session_id, title });
    await control(title);
    snap("remote-renamed");
    rpc("session.delete", { session_id });
    await control("This chat is no longer available.");
    const removed = simulator("ax");
    if (
      target(removed, answerText) ||
      target(removed, "Message Atlas") ||
      sessions().includes(session_id)
    )
      throw new Error("The deleted chat is still available.");
    snap("deleted");
    await control("Back", true);
    await control("Your Atlas", true);
    await control("Sign out", true);
    await control("Sign out this iPhone", true);
    await control("Connect your own Atlas");
    relaunch();
    await control("Connect your own Atlas");
    deepStrictEqual((await devices()).sort(), before.sort());
    snap("signed-out");
    console.log(
      "Verified pairing, tabs, saved appearance, approval, draft recovery, chat feedback, cancel edit, remote ratings, rename, deletion and sign-out. Screenshots in",
      output,
    );
  } finally {
    simulator("kill");
  }
}
verify().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
