// Settings › Language opened in the main window, and what its tests read of it: a provider's card,
// its sheet opened from the card, the saves and subscriptions sent, a key pasted, the Model
// choice's options, and a model typed under Another model….
import { screen, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import type { RpcMethods } from "../../src/contract/generated";
import type { ServerConnection } from "../../src/preload/bridge";
import { FakeEngine } from "./fake-engine";
import type { FakeSelfHosting } from "./fake-self-hosting";
import { openMainWindow, railTo } from "./open-main-window";

export const CLAUDE_KEY = "sk-ant-api03-the-users-own-key";
export const OPENAI_KEY = "sk-proj-the-users-own-openai-key";

type Found = ReturnType<typeof within>;

export const saves = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "model_key.save"
      ? [request.params as RpcMethods["model_key.save"]["params"]]
      : [],
  );

/** The subscriptions chosen, as sent. */
export const uses = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "model_key.use_subscription"
      ? [request.params as RpcMethods["model_key.use_subscription"]["params"]]
      : [],
  );

/** The Model choice's options, as the user reads them. */
export const offered = (sheet: Found) =>
  within(sheet.getByRole("combobox", { name: "Model" }))
    .getAllByRole("option")
    .map((each) => each.textContent);

/** `key` pasted into its provider's key box, as a user brings a key from the provider's page, not
 * typed a character at a time (each one draws the whole Settings page again). */
export async function pasteKey(user: UserEvent, sheet: Found, label: string, key: string) {
  await user.click(sheet.getByLabelText(label));
  await user.paste(key);
}

/** Another model…, then `name` typed in its box. */
export async function typeModel(user: UserEvent, sheet: Found, name: string) {
  await user.selectOptions(sheet.getByRole("combobox", { name: "Model" }), "Another model…");
  await user.type(sheet.getByRole("textbox", { name: "Model name" }), name);
}

export const ELSEWHERE: ServerConnection = {
  serverUrl: "https://atlas.example.com",
  token: "engine-token",
  selfHosted: true,
};

/** The card named `name` in Settings › Language. */
export const card = (section: Found, name: string) =>
  within(section.getByRole("listitem", { name }));

/** Presses `key` (Set up, Change) on the card named `name` and returns the sheet it opens. */
export async function sheetOf(
  user: UserEvent,
  section: Found,
  name: string,
  { key = "Set up", title = `${name} key` }: { key?: string; title?: string } = {},
) {
  await user.click(await section.findByRole("button", { name: `${key} ${name}` }));
  return within(await screen.findByRole("dialog", { name: title }));
}

export async function openLanguage(
  engine = new FakeEngine(),
  {
    selfHosting,
    ...where
  }: { server?: ServerConnection; platform?: string; selfHosting?: FakeSelfHosting } = {},
) {
  const page = await openMainWindow({
    engine,
    ...where,
    ...(selfHosting ? { bridge: { selfHosting: selfHosting.bridge } } : {}),
  });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Language",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Language" }));
  return { ...page, engine, section };
}
