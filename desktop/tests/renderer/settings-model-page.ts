// Settings › Model opened in the main window, and what its tests read of it: the saves sent, the
// Model choice's options, and a model typed under Another model….
import { screen, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import type { RpcMethods } from "../../src/contract/generated";
import type { ServerConnection } from "../../src/preload/bridge";
import { FakeEngine } from "./fake-engine";
import type { FakeSelfHosting } from "./fake-self-hosting";
import { openMainWindow, railTo } from "./open-main-window";

export const CLAUDE_KEY = "sk-ant-api03-the-users-own-key";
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

export const OPENAI_KEY = "sk-proj-the-users-own-openai-key";

/** The Model choice's options, as the user reads them. */
export const offered = (form: ReturnType<typeof within>) =>
  within(form.getByRole("combobox", { name: "Model" }))
    .getAllByRole("option")
    .map((each) => each.textContent);

/** `key` pasted into its provider's key box, as a user brings a key from the provider's page, not
 * typed a character at a time (each one draws the whole Settings page again). */
export async function pasteKey(
  user: UserEvent,
  form: ReturnType<typeof within>,
  provider: string,
  key: string,
) {
  await user.click(form.getByLabelText(`${provider} key`));
  await user.paste(key);
}

/** Another model…, then `name` typed in its box. */
export async function typeModel(user: UserEvent, form: ReturnType<typeof within>, name: string) {
  await user.selectOptions(form.getByRole("combobox", { name: "Model" }), "Another model…");
  await user.type(form.getByRole("textbox", { name: "Model name" }), name);
}

export const ELSEWHERE: ServerConnection = {
  serverUrl: "https://atlas.example.com",
  token: "engine-token",
  selfHosted: true,
};

export async function openModel(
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
      name: "Model",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Model" }));
  return { ...page, engine, section };
}
