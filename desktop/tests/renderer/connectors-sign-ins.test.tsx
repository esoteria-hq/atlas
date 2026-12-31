// Signing in to a connector from its tile and drawer, and what a sign-in needs the user to know.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { SignInProblem } from "../../src/contract/generated";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses, pickKind } from "./open-main-window";
import { agreeToGoogle } from "./google-notice";

async function openConnectors(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Plugins" });
  return page;
}

const ADMIN_MUST_APPROVE: SignInProblem = {
  provider: "microsoft",
  text: "Not connected: your company's IT admin needs to approve Atlas first.",
  admin_link: "https://login.microsoftonline.com/organizations/v2.0/adminconsent?client_id=x",
};

const connected = () => screen.getByRole("region", { name: /^Connected/ });
const addMore = () => screen.getByRole("region", { name: "Add an app" });
const tilesIn = (region: HTMLElement) =>
  within(region)
    .queryAllByRole("article")
    .map((tile) => tile.getAttribute("aria-label"));
const comeBack = () =>
  act(async () => {
    fireEvent.focus(window);
  });

describe("Connectors → signing in", () => {
  it("shows each app once: one Connect Google, and no list of accounts above the tiles", async () => {
    await openConnectors(new FakeEngine());

    await screen.findByRole("region", { name: "Add an app" });
    expect(screen.getAllByRole("button", { name: "Connect Google" })).toHaveLength(1);
    expect(screen.queryByRole("region", { name: "Connections" })).toBeNull();
  });

  it("a connected tile says the products the rep allowed on that account", async () => {
    const engine = new FakeEngine();
    engine.connect("priya@acme.com", ["Gmail", "Calendar"]);
    engine.connect("priya@example.com", []);
    await openConnectors(engine);

    const work = within(connected()).getByRole("article", { name: "Google, priya@acme.com" });
    expect(work.getAttribute("title")).toContain("Gmail · Calendar");
    const own = within(connected()).getByRole("article", { name: "Google, priya@example.com" });
    expect(own.getAttribute("title")).toContain("No products allowed.");
  });

  it("two healthy Google cards do not repeat the email in the heading, while lost cards keep it to stay distinct", async () => {
    const engine = new FakeEngine();
    engine.connect("priya@acme.com");
    engine.connect("priya@example.com");
    engine.signedOut("priya@acme.com", "Google no longer accepts Atlas's sign-in.");
    await openConnectors(engine);

    const lost = screen.getByRole("article", {
      name: "Google, priya@acme.com, needs you",
    });
    expect(lost.querySelector("b")).toHaveTextContent(/^Google, priya@acme\.com$/);
    expect(within(lost).getByText("Needs reconnecting")).toBeInTheDocument();
    expect(
      within(lost).getByRole("button", { name: "Manage Google, priya@acme.com" }),
    ).toBeVisible();

    const healthy = within(connected()).getByRole("article", { name: "Google, priya@example.com" });
    expect(healthy.querySelector("b")).toHaveTextContent(/^Google$/);
    expect(within(healthy).getByText("priya@example.com")).toBeInTheDocument();
    expect(
      within(healthy).getByRole("button", { name: "Manage Google, priya@example.com" }),
    ).toBeVisible();
  });

  it("Manage adds another account of the same app, which lands as a tile of its own", async () => {
    const engine = new FakeEngine();
    engine.connect("priya@acme.com");
    const { user, openSignIn } = await openConnectors(engine);

    await user.click(within(connected()).getByRole("button", { name: "Manage Google" }));
    const drawer = screen.getByRole("dialog", { name: "Google" });
    expect(within(drawer).getByText("Gmail · Calendar · Drive")).toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Add account" }));
    expect(drawer).toHaveTextContent("Signing in again as priya@acme.com changes what Atlas");
    await agreeToGoogle(user, drawer);

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith(
        "https://accounts.google.com/o/oauth2/v2/auth?state=1",
      ),
    );
    engine.connect("priya@example.com");
    await comeBack();

    await waitFor(() => expect(statuses()).toContain("Connected as priya@example.com."));
    expect(tilesIn(connected())).toEqual(["Google, priya@acme.com", "Google, priya@example.com"]);
  });

  it("while the user signs in, the drawer explains Google's page without telling them to bypass an unsafe warning", async () => {
    const engine = new FakeEngine();
    const { user } = await openConnectors(engine);

    await user.click(await within(addMore()).findByRole("button", { name: "Connect Google" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Google" });
    await agreeToGoogle(user, drawer);

    const status = await within(drawer).findByText(/Finish signing in in your browser/);
    expect(status).toHaveTextContent(
      "Pick your Google account, choose what Atlas may access, then press Continue.",
    );
    expect(status.textContent).not.toMatch(/unsafe/i);
  });

  it.each([
    [
      "the email the user signed in to Atlas with",
      "dana@whitfield.co",
      "google",
      ["dana@whitfield.co"],
    ],
    ["no email it can't take", "dana=sales@whitfield.co", "google", []],
    ["no email from another provider's sign-in", "dana@whitfield.co", "microsoft", []],
  ] as const)(
    "a first Google connection tells Google %s",
    async (_said, email, signedInWith, hints) => {
      const engine = new FakeEngine();
      const account = new FakeAccount({
        email,
        signed_in_with: signedInWith,
        devices: [],
        shared_key: false,
        mac_app: null,
      });
      const { user } = await openMainWindow({ engine, bridge: { account: account.bridge } });
      await railTo(user, /^Connectors/);

      await user.click(await within(addMore()).findByRole("button", { name: "Connect Google" }));
      const drawer = screen.getByRole("dialog", { name: "Connect Google" });
      await agreeToGoogle(user, drawer);

      await within(drawer).findByText(/Finish signing in in your browser/);
      expect(engine.loginHints).toEqual(hints);
    },
  );

  it("Slack's drawer says up front what to do when the company's admin must approve it", async () => {
    const engine = new FakeEngine();
    const { user, openSignIn } = await openConnectors(engine);
    await pickKind(user, /^Communication/);

    await user.click(within(addMore()).getByRole("button", { name: "Connect Slack" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Slack" });
    expect(drawer).toHaveTextContent(
      "If your company's Slack asks you to request approval, send the request; once your admin approves, connect Slack again here.",
    );
    await user.click(within(drawer).getByRole("button", { name: "Connect Slack" }));

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith("https://slack.com/oauth/v2/authorize?state=1"),
    );
    expect(drawer).toHaveTextContent(
      "Pick the workspace at the top of Slack's page, then press Allow.",
    );
  });

  it("a sign-in the company's IT must approve stops the wait and says so, with their link to copy", async () => {
    const engine = new FakeEngine();
    const { user } = await openConnectors(engine);
    await user.click(
      await within(addMore()).findByRole("button", { name: "Connect Microsoft 365" }),
    );
    const drawer = screen.getByRole("dialog", { name: "Connect Microsoft 365" });
    await user.click(within(drawer).getByRole("button", { name: "Connect Microsoft 365" }));
    await within(drawer).findByText(/Finish signing in in your browser/);

    engine.signInProblem = ADMIN_MUST_APPROVE;
    await comeBack();

    const note = await within(drawer).findByRole("alert");
    expect(note).toHaveTextContent("your company's IT admin needs to approve Atlas first");
    expect(within(note).getByLabelText("Link for your IT admin")).toHaveTextContent(
      ADMIN_MUST_APPROVE.admin_link ?? "",
    );
    await user.click(within(note).getByRole("button", { name: "Copy link" }));
    expect(await navigator.clipboard.readText()).toBe(ADMIN_MUST_APPROVE.admin_link);
    expect(within(note).getByRole("button", { name: "Copied" })).toBeInTheDocument();
    expect(within(drawer).queryByText(/Finish signing in in your browser/)).toBeNull();
    expect(
      within(drawer).getByRole("button", { name: "Connect Microsoft 365" }),
    ).toBeInTheDocument();
  });

  it("a sign-in that lands after Atlas stopped waiting turns its drawer into Manage", async () => {
    const engine = new FakeEngine();
    const { user } = await openConnectors(engine);
    await user.click(
      await within(addMore()).findByRole("button", { name: "Connect Microsoft 365" }),
    );
    const drawer = screen.getByRole("dialog", { name: "Connect Microsoft 365" });
    await user.click(within(drawer).getByRole("button", { name: "Connect Microsoft 365" }));
    await within(drawer).findByText(/Finish signing in in your browser/);
    engine.signInProblem = ADMIN_MUST_APPROVE;
    await comeBack();
    await within(drawer).findByRole("alert");

    engine.signInProblem = null;
    engine.connectMicrosoft("priya@acme.com");
    act(() => {
      for (const socket of engine.sockets)
        socket.deliver({
          jsonrpc: "2.0",
          method: "event",
          params: { type: "connections.changed", payload: {} },
        });
    });

    expect(await screen.findByRole("dialog", { name: "Microsoft 365" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Connect Microsoft 365" })).toBeNull();
  });

  it("the last sign-in that didn't connect is said on its tile and in its drawer until the next one", async () => {
    const engine = new FakeEngine();
    engine.signInProblem = ADMIN_MUST_APPROVE;
    const { user } = await openConnectors(engine);

    const tile = await within(addMore()).findByRole("article", { name: "Microsoft 365" });
    expect(tile).toHaveTextContent("your company's IT admin needs to approve Atlas first");
    expect(within(addMore()).getByRole("article", { name: "Google" })).not.toHaveTextContent(
      "IT admin",
    );
    await user.click(within(tile).getByRole("button", { name: "Connect Microsoft 365" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Microsoft 365" });
    expect(within(drawer).getByLabelText("Link for your IT admin")).toBeInTheDocument();

    await user.click(within(drawer).getByRole("button", { name: "Connect Microsoft 365" }));

    await waitFor(() => expect(within(drawer).queryByRole("alert")).toBeNull());
  });

  it("a second Microsoft account the company's IT must approve is said in Manage", async () => {
    const engine = new FakeEngine();
    engine.connectMicrosoft("priya@acme.com");
    engine.signInProblem = ADMIN_MUST_APPROVE;
    const { user } = await openConnectors(engine);

    await user.click(within(connected()).getByRole("button", { name: "Manage Microsoft 365" }));

    const drawer = screen.getByRole("dialog", { name: "Microsoft 365" });
    expect(within(drawer).getByRole("alert")).toHaveTextContent(ADMIN_MUST_APPROVE.text);
    expect(within(drawer).getByLabelText("Link for your IT admin")).toBeInTheDocument();
  });

  it("a connection that needs reconnecting says why in its drawer", async () => {
    const engine = new FakeEngine();
    engine.connect("priya@acme.com");
    engine.signedOut("priya@acme.com", "Google no longer accepts Atlas's sign-in.");
    const { user } = await openConnectors(engine);

    await user.click(
      within(screen.getByRole("article", { name: "Google, needs you" })).getByRole("button", {
        name: "Reconnect Google",
      }),
    );

    expect(screen.getByRole("dialog", { name: "Reconnect Google" })).toHaveTextContent(
      "Needs reconnecting: Google no longer accepts Atlas's sign-in.",
    );
  });

  it("Slack's Manage names the workspace, its address, and the rep there", async () => {
    const engine = new FakeEngine();
    engine.connectSlack("priya@acme.com", "Priya", { name: "Acme", address: "acme.slack.com" });
    const { user } = await openConnectors(engine);

    await user.click(within(connected()).getByRole("button", { name: "Manage Slack" }));

    const drawer = screen.getByRole("dialog", { name: "Slack" });
    expect(within(drawer).getByText("Acme, acme.slack.com")).toBeInTheDocument();
    expect(within(drawer).getByText("Priya · priya@acme.com")).toBeInTheDocument();
  });

  it("a CRM's Manage names its account and the rep there", async () => {
    const engine = new FakeEngine();
    engine.connectCrm("hubspot", "maya@northwind.io", "Maya Chen", { name: "northwind.io" });
    const { user } = await openConnectors(engine);

    await user.click(within(connected()).getByRole("button", { name: "Manage HubSpot" }));

    const drawer = screen.getByRole("dialog", { name: "HubSpot" });
    expect(within(drawer).getByText("CRM account")).toBeInTheDocument();
    expect(within(drawer).getByText("northwind.io")).toBeInTheDocument();
    expect(within(drawer).getByText("Maya Chen · maya@northwind.io")).toBeInTheDocument();
  });

  it("Connect Salesforce opens Salesforce's login page in the browser", async () => {
    const engine = new FakeEngine();
    engine.providers = [...engine.providers, "salesforce"];
    const { user, openSignIn } = await openConnectors(engine);
    await pickKind(user, /^Sales/);
    await user.click(within(addMore()).getByRole("button", { name: "Connect Salesforce" }));

    await user.click(screen.getByRole("button", { name: "Connect Salesforce" }));

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith(
        "https://login.salesforce.com/services/oauth2/authorize?state=1",
      ),
    );
    expect(document.body).toHaveTextContent(
      "Log in to your company's Salesforce, then press Allow.",
    );
  });

  it("a sign-in Atlas couldn't start says why in its drawer", async () => {
    const engine = new FakeEngine();
    const { user } = await openConnectors(engine);
    await user.click(await within(addMore()).findByRole("button", { name: "Connect Google" }));
    engine.startRefusal = "Google's sign-in page is on an address Atlas won't open.";

    await agreeToGoogle(user, screen.getByRole("dialog", { name: "Connect Google" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Atlas couldn't start connecting. Google's sign-in page is on an address Atlas won't open.",
    );
  });
});
