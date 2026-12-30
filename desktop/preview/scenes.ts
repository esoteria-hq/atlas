// The moments the preview can open on besides the everyday app (`?scene=` in its address): the
// takeovers, the quiet bars, an update and an empty stack. Each changes the world, this computer or
// what main answers before the window opens.
import type { PlanVerdict, SignInVerdict, UpdateState } from "../src/preload/bridge";
import { CURRENT, FakeAccount } from "../tests/renderer/fake-bridge";
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { engineSkill } from "../tests/renderer/fake-skills";
import { AREAS } from "../src/renderer/app/work/areas";
import { FakeComputer } from "../tests/renderer/fake-grants";
import { seedAreas } from "./world-areas";
import { seedDealsAndCompanies } from "./world-rolodex";
import { seedSites } from "./world-sites";
import { WAITING } from "./world-cards";

export const SCENES = {
  app: "The everyday app: the sample world, everything allowed.",
  onboarding: "A computer that hasn't finished onboarding: Let Atlas in.",
  "back-in": "macOS took Accessibility away: Let Atlas back in.",
  "signed-out": "The server refuses this computer's token: Signed out, with Check again.",
  "plan-ended": "The Account's Plan ended: Atlas is paused, and who is signed in.",
  "plan-none": "Signed in to an Account with no Plan: Start your Atlas.",
  "plan-full": "The server has no room for another Atlas: Atlas is at capacity.",
  "plan-building": "Paid, and the Atlas is still being built: Setting up.",
  offline: "Atlas can't be reached: Checking connection, then Atlas is offline.",
  "update-ready": "A newer build is downloaded: its card above the account row, with what is new.",
  "update-required": "This build is older than the server talks to: Update required.",
  health: "A connection needs the rep: the health line, and its row on Connectors.",
  empty: "Nothing waits for the rep's yes: the empty Approvals and Home.",
  "first-run":
    "A new user signed in to Atlas with Google, nothing connected: Home's first run and the account offer.",
  "failed-before":
    "Two Slack posts back after a send failed before Slack reconnected (V18, fixture): open and as a row.",
  "failed-before-twin": "The same two Slack posts with no V18 mark, to compare to the pixel.",
  "first-three":
    'An email lit by arrival on Needs you whose engine asks first (V7, fixture); say("send it") in the console opens the question.',
  "first-three-twin": "The same email with no V7 rule: today's arrival, safe words only.",
  capsule: "The capsule after a Compose press drafted an email: Send and Not now in its sheet.",
  "capsule-click-only": "The capsule with a click-only card drafted: Open in Approvals instead.",
  "capsule-working":
    "The capsule while a Compose press works: one step line as each step comes in.",
  "capsule-meeting-call":
    "A call holds the microphone: Record audio or Not now in a card, its line running out.",
  "capsule-meeting-soon":
    "A meeting about to start: when, where and who, Open brief, and Join & record or Not now.",
  "capsule-meeting-check-in":
    "Two hours into a recording: Still in the meeting? in the capsule itself, Keep or Stop.",
  "acting-starter":
    "Sales with a start that acts in HubSpot pressed: its sentence waits in the box for Return (S-6).",
  "revised-invite":
    "An invite Atlas changed, waiting on Needs you: its time and notes changed in this revision, marked in its lines (Fable 2026-11-13, the changed highlight).",
  "revised-draft":
    "An email Atlas redrafted, waiting on Needs you: its subject and body changed in this revision (Fable 2026-11-13, the changed mark).",
  sites:
    "Make with Sites and apps: twelve projects from the typed fixture (the engine cannot list jobs across chats yet, V79).",
  "site-view":
    "One project's site view from the same fixture: its picture, its name and its Changes.",
} as const;

export type Scene = keyof typeof SCENES;

/** The scene an address asks for; the everyday app for none or one it doesn't know. */
export function sceneOf(search: string): Scene {
  const asked = new URLSearchParams(search).get("scene") ?? "app";
  return isScene(asked) ? asked : "app";
}

const isScene = (asked: string): asked is Scene => Object.hasOwn(SCENES, asked);

/** This computer in `scene`: onboarded with everything allowed, unless the scene says not. */
export function computerIn(scene: Scene): FakeComputer {
  const computer = new FakeComputer({ onboarded: scene !== "onboarding" });
  // Onboarding: each switch opened in System Settings is turned on there.
  computer.turnsOnInSettings = scene === "onboarding";
  if (scene === "onboarding") {
    computer.macApps = [
      { connector: "mac_apps", on: false, needsPermission: false },
      { connector: "mac_screen_control", on: false, needsPermission: false },
    ];
    return computer;
  }
  computer.allowAll();
  computer.addFiles({ on: true });
  if (scene === "back-in") {
    computer.states.accessibility = "denied";
    computer.findLost(["accessibility"]);
  }
  return computer;
}

const PLAN_SCENES: Partial<Record<Scene, PlanVerdict>> = {
  "plan-ended": "locked",
  "plan-none": "no-plan",
  "plan-full": "full",
  "plan-building": "setting-up",
};

/** The Account whose Plan stops Atlas in `scene`; null in any other. */
export function stoppedAccountIn(scene: Scene): FakeAccount | null {
  const stopped = PLAN_SCENES[scene];
  if (!stopped) return null;
  const ended = Date.UTC(2026, 11, 20, 12) / 1000;
  return new FakeAccount(
    {
      email: "jordan.avery@example.com",
      signed_in_with: "google",
      devices: [],
      shared_key: false,
      mac_app: null,
    },
    {
      plan: stopped,
      kind: stopped === "locked" || stopped === "setting-up" ? "paid" : null,
      until: null,
      since: null,
      kept_until: stopped === "locked" ? ended + 90 * 86_400 : null,
      ended_at: stopped === "locked" ? ended : null,
      renews: false,
      payment_failed: false,
      works_until: null,
      manage: "/plan",
      price: "$259 a month",
      can_pay: true,
    },
  );
}

/** What main's sign-in check answers in `scene`. */
export function verdictIn(scene: Scene): SignInVerdict {
  const stopped = PLAN_SCENES[scene];
  if (stopped) return stopped;
  if (scene === "signed-out") return "signed-out";
  return scene === "offline" ? "unreachable" : "signed-in";
}

/** Where this app stands against the server's builds in `scene`. */
export function updateIn(scene: Scene): UpdateState {
  if (scene === "update-ready")
    return {
      ...CURRENT,
      latest: "0.4.3",
      available: true,
      checks: true,
      canUpdate: true,
      phase: "ready",
      latestNotes: {
        new: [{ name: "What's new", sentence: "Each new version of Atlas says what changed." }],
        fixed: ["A chat no longer turns bold again after a check-back."],
        moreFixes: 2,
      },
    };
  if (scene === "update-required")
    return {
      ...CURRENT,
      latest: "0.5.0",
      minVersion: "0.5.0",
      available: true,
      tooOld: true,
      checks: true,
      canUpdate: true,
      phase: "ready",
    };
  return CURRENT;
}

/** The world as `scene` finds it, once seeded. */
export function worldIn(scene: Scene, engine: FakeEngine): void {
  // A refused token looks like a socket that won't open.
  engine.refusing =
    scene === "signed-out" || scene === "offline" || PLAN_SCENES[scene] !== undefined;
  // HubSpot's connection and its stuck card on Needs you are lost together, or neither is.
  if (scene !== "health") engine.executions.delete("lost-hubspot");
  else {
    const hubspot = engine.connections.find((each) => each.provider === "hubspot");
    if (hubspot) engine.lose(hubspot.id, "HubSpot stopped accepting Atlas's sign-in.");
  }
  if (scene === "empty") {
    engine.cards.clear();
    engine.executions.clear();
  }
  // The area pages' starts need their skills listed, as an Atlas in use has them.
  if (scene !== "empty") {
    engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
    // Someone new has no deals, no people and no job going.
    if (scene !== "first-run") {
      seedAreas(engine);
      seedDealsAndCompanies(engine);
    }
  }
  if (scene.startsWith("failed-before")) returnedPosts(engine, scene === "failed-before");
  if (scene.startsWith("first-three")) firstThree(engine, scene === "first-three");
  if (scene === "revised-draft") revisedDraft(engine);
  if (scene === "revised-invite") revisedInvite(engine);
  if (scene === "sites" || scene === "site-view") seedSites(engine);
}

/** The changed highlight's scene: one waiting invite on Needs you whose newest revision moved its
 * time and changed its notes, so both lines wear the highlight on their words. Nothing is sent. */
function revisedInvite(engine: FakeEngine): void {
  const invite = WAITING.find((card) => card.id === "c-invite");
  engine.cards.clear();
  engine.executions.clear();
  if (!invite) return;
  engine.cards.set(invite.id, {
    ...structuredClone(invite),
    place: "approvals",
    proposed_at: Date.now() / 1000 - 5 * 60,
    changed_in_revision: ["start", "description"],
  });
}

/** The changed mark's scene: one waiting email on Needs you whose newest revision changed its
 * subject and body, so both fields wear the mark a revised field wears. Nothing is sent. */
function revisedDraft(engine: FakeEngine): void {
  const email = WAITING.find((card) => card.id === "c-nudge");
  engine.cards.clear();
  engine.executions.clear();
  if (!email) return;
  engine.cards.set(email.id, {
    ...structuredClone(email),
    place: "approvals",
    proposed_at: Date.now() / 1000 - 5 * 60,
    changed_in_revision: ["subject", "body"],
  });
}

/** The first-three scene: one email lit by arrival on Needs you, whose engine holds the
 * first-three count and asks first (`asks`), or has no rule (its twin). */
function firstThree(engine: FakeEngine, asks: boolean): void {
  const email = WAITING.find((card) => card.id === "c-nudge");
  engine.cards.clear();
  engine.executions.clear();
  if (!email) return;
  engine.cards.set(email.id, {
    ...structuredClone(email),
    place: "approvals",
    proposed_at: Date.now() / 1000 - 5 * 60,
    ...(asks && { spoken_confirm: { question: "Send it to Nina?", wait_ms: 30_000 } }),
  });
}

/** The returned-posts scene: Needs you holding two Slack posts and nothing else, each marked as a
 * card whose send failed before Slack came back (`marked`), or not (its twin). */
function returnedPosts(engine: FakeEngine, marked: boolean): void {
  const slack = WAITING.find((card) => card.kind === "slack.send");
  const connection = engine.connections.find((each) => each.provider === "slack");
  engine.cards.clear();
  engine.executions.clear();
  if (!slack || !connection) return;
  const posts = [
    { id: "c-slack-back", minutes: 5, label: "Acme pilot update" },
    { id: "c-slack-back-2", minutes: 40, label: "Fabrikam pilot wrap" },
  ];
  for (const { id, minutes, label } of posts)
    engine.cards.set(id, {
      ...structuredClone(slack),
      id,
      place: "approvals",
      summary: `Slack to #deals: ${label}`,
      heading: `Post in #deals: ${label}`,
      yes_word: "Post",
      proposed_at: Date.now() / 1000 - minutes * 60,
      ...(marked && {
        lifecycle: {
          status: "pending" as const,
          failed_before: {
            at: Date.now() / 1000 - (minutes + 20) * 60,
            connection_id: connection.id,
          },
        },
      }),
    });
}
