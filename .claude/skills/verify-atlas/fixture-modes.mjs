// Provenance and model-key isolation for driver-owned fixture engines.
import { randomBytes } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

export const FIXTURES = {
  "nine-apis": "nine-api-engine.py",
  "four-apis": "four-api-engine.py",
  "own-key": "own-key-engine.py",
  image: "image-engine.py",
  "chatgpt-plan": "chatgpt-plan-engine.py",
  "two-plans": "two-plans-engine.py",
  "own-app": "own-app-engine.py",
  "built-in": "built-in-engine.py",
  "own-slack": "own-slack-engine.py",
  "hosted-mcp": "hosted-mcp-engine.py",
  "money-apps": "money-apps-engine.py",
  productivity: "productivity-engine.py",
  "first-discovery": "first-discovery-engine.py",
  rolodex: "rolodex-engine.py",
  "live-productivity": "live-productivity-engine.py",
  "live-first-look": "live-first-look-engine.py",
  "live-crm": "live-crm-engine.py",
  "live-briefs": "live-briefs-engine.py",
  "live-suggestions": "suggestions-engine.py",
  "two-macs": "two-macs-engine.py",
  "switched-off-computer": "switched-off-computer-engine.py",
  "coding-jobs": "coding-jobs-engine.py",
};

// The fixtures that call the configured model live, over synthetic providers only.
const LIVE = new Set([
  "live-productivity",
  "live-first-look",
  "live-crm",
  "live-briefs",
  "live-suggestions",
]);

/** A fixture whose model and suppliers are all scripted: nothing it does is billed or reaches anyone. */
export const scriptedFixture = (name) => Object.hasOwn(FIXTURES, name ?? "") && !LIVE.has(name);

export const productivityFixture = (name) =>
  ["productivity", "live-productivity", "live-first-look"].includes(name);

export const fixtureWaitMs = (name) => (LIVE.has(name) ? 180_000 : 30_000);

// Each Model API's key (atlas/harness/model_apis.py), by the name models.yaml's `llm.apis` uses.
export const MODEL_KEYS = {
  openai: "OPENAI_API_KEY",
  kimi: "MOONSHOT_API_KEY",
  deepseek: "DEEPSEEK_API_KEY",
};

// The key of the model config/models.yaml configures (`llm.model`, its API under `llm.apis`);
// OpenAI's when the file doesn't say.
export function configuredModelKey(modelsYaml) {
  const model = /^ {2}model:\s*(\S+)/m.exec(modelsYaml)?.[1];
  const apis = /^ {2}apis:\n((?: {4}.*\n?)*)/m.exec(modelsYaml)?.[1] ?? "";
  const api = apis
    .split("\n")
    .map((line) => /^ {4}(\S+):\s*(\w+)/.exec(line))
    .find((found) => found && found[1] === model)?.[2];
  return MODEL_KEYS[api] ?? MODEL_KEYS.openai;
}

// The developer's key file (`~/.atlas/keys.env`, KEY=value lines) fills what the shell left
// unset: the model keys always, and with `accounts` (a kept run signing real accounts in) every
// name in it. The shell's own values win; within the file the last line wins, as sourcing it
// would. Returns the names it filled, never their values.
export function keyFileEnvironment(environment, keyFileText, { accounts }) {
  const result = { ...environment };
  const loaded = [];
  const modelKeys = new Set(Object.values(MODEL_KEYS));
  for (const line of (keyFileText ?? "").split("\n")) {
    const found = /^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)=(.*)$/.exec(line);
    if (!found) continue;
    const [, name, raw] = found;
    if (environment[name]) continue;
    if (!accounts && !modelKeys.has(name)) continue;
    result[name] = raw.trim().replace(/^(["'])(.*)\1$/, "$2");
    if (!loaded.includes(name)) loaded.push(name);
  }
  return { environment: result, loaded };
}

// The engine's environment for `up`: the shell's, gaps filled from the developer's key file,
// then the fixture's model-key isolation. Prints the key names it loaded, never their values.
export function runEnvironment({ repo, home, fixture, accounts, keyFile = join(homedir(), ".atlas", "keys.env") }) {
  const modelKey = configuredModelKey(readFileSync(join(repo, "config", "models.yaml"), "utf8"));
  const keys = keyFileEnvironment(
    { ...process.env, ATLAS_HOME: home },
    existsSync(keyFile) ? readFileSync(keyFile, "utf8") : undefined,
    { accounts },
  );
  if (keys.loaded.length > 0)
    console.log(`keys from ~/.atlas/keys.env: ${keys.loaded.join(", ")}`);
  return { env: fixtureEnvironment(fixture, keys.environment, modelKey), modelKey };
}

/** The profile's own Vault key (32 random bytes, URL-safe base64), made on its first run. */
export function profileVaultKey(home) {
  const file = join(home, "verify-vault.key");
  if (!existsSync(file))
    writeFileSync(file, `${randomBytes(32).toString("base64url")}=\n`, { mode: 0o600 });
  return readFileSync(file, "utf8").trim();
}

// A scripted fixture gets no model key at all; the live one needs the configured model's.
export function fixtureEnvironment(
  name,
  environment,
  modelKey = MODEL_KEYS.openai,
) {
  const result = { ...environment };
  if (name && !LIVE.has(name))
    for (const key of Object.values(MODEL_KEYS)) delete result[key];
  if (LIVE.has(name) && !result[modelKey])
    throw new Error(`The ${name} fixture requires ${modelKey}.`);
  return result;
}

export function fixtureLabel(name) {
  return LIVE.has(name)
    ? "live model; synthetic providers; no real provider actions"
    : `scripted ${name} fixture: real engine and UI, no live-model judgment`;
}
