// Connecting an app that takes a sign-in or a pasted key (Linear, GitHub, Stripe): where Atlas can
// sign in, Connect comes first and the key is folded under "Paste a key instead"; where only the
// user's own app could sign in and none is saved yet, the key comes first and the own app is folded;
// where only an admin may sign in (Stripe's app), the key stays in view; and where Atlas can't sign
// in at all, the key alone.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { LINEAR, STRIPE } from "./fake-catalogue";
import { openMainWindow, railTo, statuses } from "./open-main-window";

const LINEAR_KEY = "lin_api_atlas";

const engineRequests = (engine: FakeEngine, method: string) =>
  engine.requests.filter((request) => request.method === method).map((request) => request.params);

async function openDrawer(engine: FakeEngine, name: string) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  const add = await screen.findByRole("region", { name: "Add an app" });
  await page.user.click(await within(add).findByRole("button", { name: `Connect ${name}` }));
  return { ...page, drawer: screen.getByRole("dialog", { name: `Connect ${name}` }) };
}

function withLinear(): FakeEngine {
  const engine = new FakeEngine();
  engine.connectorEntries = [...engine.connectorEntries, LINEAR];
  return engine;
}

describe("Connectors → a sign-in or a pasted key", () => {
  it("where Atlas signs in to Linear, Connect comes first and the key is folded away", async () => {
    const engine = withLinear();
    engine.providers.push("linear");
    const { drawer } = await openDrawer(engine, "Linear");

    expect(within(drawer).getByRole("button", { name: "Connect Linear" })).toBeEnabled();
    expect(within(drawer).getByText("Paste a key instead")).toBeVisible();
    expect(within(drawer).getByLabelText("Linear key")).not.toBeVisible();
    expect(within(drawer).queryByText("Use your own Linear app instead")).toBeNull();
  });

  it("a Linear key pasted under the fold connects it", async () => {
    const engine = withLinear();
    engine.providers.push("linear");
    engine.appKey("linear", LINEAR_KEY, "priya@acme.com");
    const { user, drawer, computer } = await openDrawer(engine, "Linear");

    await user.click(within(drawer).getByText("Paste a key instead"));
    expect(
      within(drawer).getByText(
        "In Linear, open Settings, then Security & access, and make a personal API key.",
      ),
    ).toBeVisible();
    await user.click(within(drawer).getByRole("button", { name: "Open Linear's settings" }));
    expect(computer.linksOpened).toEqual(["https://linear.app/settings/account/security"]);
    await user.type(within(drawer).getByLabelText("Linear key"), LINEAR_KEY);
    await user.click(within(drawer).getByRole("button", { name: "Connect Linear with key" }));

    await waitFor(() => expect(statuses()).toContain("Linear connected as priya@acme.com."));
    expect(engineRequests(engine, "connection.add_key")).toEqual([
      { connector: "linear", key: LINEAR_KEY, settings: {} },
    ]);
  });

  it("a Linear key Linear refuses is said in the drawer, the key still there to fix", async () => {
    const engine = withLinear();
    engine.providers.push("linear");
    const { user, drawer } = await openDrawer(engine, "Linear");

    await user.click(within(drawer).getByText("Paste a key instead"));
    await user.type(within(drawer).getByLabelText("Linear key"), "lin_api_wrong");
    await user.click(within(drawer).getByRole("button", { name: "Connect Linear with key" }));

    expect(await within(drawer).findByRole("alert")).toHaveTextContent(
      "Linear didn't accept that key. Check you copied all of it, then try again.",
    );
    expect(within(drawer).getByLabelText("Linear key")).toHaveValue("lin_api_wrong");
  });

  it("where the user's own Linear app is saved, Connect signs in through it and the key is folded", async () => {
    const engine = withLinear();
    engine.offerOwnApp("linear", "own-linear-client");
    const { drawer } = await openDrawer(engine, "Linear");

    expect(within(drawer).getByLabelText("Your Linear app's client ID")).toHaveTextContent(
      "own-linear-client",
    );
    expect(within(drawer).getByRole("button", { name: "Connect Linear" })).toBeEnabled();
    expect(within(drawer).getByLabelText("Linear key")).not.toBeVisible();
  });

  it("on a Self-hosted Atlas with no Linear app yet, the key comes first and the own app is folded", async () => {
    const engine = withLinear();
    engine.offerOwnApp("linear");
    engine.appKey("linear", LINEAR_KEY, "priya@acme.com");
    const { user, drawer } = await openDrawer(engine, "Linear");

    expect(within(drawer).queryByRole("button", { name: "Connect Linear" })).toBeNull();
    expect(within(drawer).getByLabelText("Linear key")).toBeVisible();
    const steps = within(drawer).getByRole("list", { name: "Making your Linear app" });
    expect(steps).not.toBeVisible();

    await user.click(within(drawer).getByText("Use your own Linear app instead"));
    expect(steps).toBeVisible();
    expect(within(drawer).getByRole("button", { name: "Save your Linear app" })).toBeVisible();

    await user.type(within(drawer).getByLabelText("Linear key"), LINEAR_KEY);
    await user.click(within(drawer).getByRole("button", { name: "Connect Linear with key" }));
    await waitFor(() => expect(statuses()).toContain("Linear connected as priya@acme.com."));
  });

  it("where Esoteria's desktop app signs in to Linear, Connect comes first with both the key and the own app folded", async () => {
    const engine = withLinear();
    engine.offerBuiltInApp("linear");
    const { user, drawer, openSignIn } = await openDrawer(engine, "Linear");

    expect(within(drawer).getByText("Paste a key instead")).toBeVisible();
    expect(within(drawer).getByLabelText("Linear key")).not.toBeVisible();
    expect(within(drawer).getByText("Use your own Linear app instead")).toBeVisible();
    expect(within(drawer).getByRole("list", { name: "Making your Linear app" })).not.toBeVisible();

    await user.click(within(drawer).getByRole("button", { name: "Connect Linear" }));
    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith("https://linear.app/oauth/authorize?state=1"),
    );
  });

  it("where Atlas on another computer can't sign in to Linear, the drawer says why and opens Paste a key", async () => {
    const engine = withLinear();
    engine.offerBuiltInApp("linear");
    engine.startRefusal =
      "Linear signs in with one click only on the computer Atlas runs on. Connect it from here with Paste a key instead.";
    const { user, drawer, openSignIn } = await openDrawer(engine, "Linear");

    await user.click(within(drawer).getByRole("button", { name: "Connect Linear" }));

    expect(await within(drawer).findByRole("alert")).toHaveTextContent(
      "Linear signs in with one click only on the computer Atlas runs on.",
    );
    expect(within(drawer).getByLabelText("Linear key")).toBeVisible();
    expect(openSignIn).not.toHaveBeenCalled();
  });

  it("where only a Stripe admin may sign in, the key stays in view beside Connect", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "stripe"];
    engine.connectorEntries = [STRIPE, ...engine.connectorEntries];
    const { drawer } = await openDrawer(engine, "Stripe");

    expect(within(drawer).getByRole("button", { name: "Connect Stripe" })).toBeEnabled();
    expect(within(drawer).getByText("Or paste a Stripe key")).toBeVisible();
    expect(within(drawer).getByLabelText("Stripe key")).toBeVisible();
    expect(within(drawer).queryByText("Paste a key instead")).toBeNull();
  });

  it("where Atlas can't sign in to GitHub and offers no app of the user's own, the key alone connects it", async () => {
    const engine = new FakeEngine();
    engine.appKey("github", "github_pat_atlas", "priya");
    const { user, drawer } = await openDrawer(engine, "GitHub");

    expect(within(drawer).queryByRole("button", { name: "Connect GitHub" })).toBeNull();
    expect(within(drawer).queryByText("Paste a key instead")).toBeNull();
    await user.type(within(drawer).getByLabelText("GitHub key"), "github_pat_atlas");
    await user.click(within(drawer).getByRole("button", { name: "Connect GitHub with key" }));

    await waitFor(() => expect(statuses()).toContain("GitHub connected as priya."));
    expect(engineRequests(engine, "connection.add_key")).toEqual([
      { connector: "github", key: "github_pat_atlas", settings: {} },
    ]);
  });
});
