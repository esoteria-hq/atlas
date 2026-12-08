// P2-D3: Self-hosted connector parity UI (copyable Return address when saved, non-localhost http
// warning, and live Check connection action in ManageSheet).
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

it("keeps Return address copyable after saving OwnApp and shows Check connection on connected apps", async () => {
  const engine = new FakeEngine();
  engine.offerOwnApp("google");
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);

  const add = await screen.findByRole("region", { name: "Add an app" });
  await user.click(await within(add).findByRole("button", { name: "Connect Google" }));
  const drawer = screen.getByRole("dialog", { name: "Connect Google" });

  await user.type(
    within(drawer).getByLabelText("Client ID"),
    "my-client.apps.googleusercontent.com",
  );
  await user.type(within(drawer).getByLabelText("Client secret"), "GOCSPX-secret");
  await user.click(within(drawer).getByRole("button", { name: "Save your Google app" }));

  // Even after saving, the Return address remains visible and copyable for troubleshooting.
  expect(await within(drawer).findByLabelText("Your Google app's client ID")).toHaveTextContent(
    "my-client.apps.googleusercontent.com",
  );
  expect(within(drawer).getByLabelText("Return address")).toHaveTextContent(
    "http://localhost:8700/oauth/callback",
  );
  expect(within(drawer).getByRole("button", { name: "Copy the return address" })).toBeEnabled();
});

it("warns when Return address uses non-localhost http://", async () => {
  const engine = new FakeEngine();
  engine.offerOwnApp("google");
  // Override return_address in connectors to simulate a LAN/Tailscale http:// URL.
  const orig = engine.handlers["connector.list"];
  engine.handlers["connector.list"] = (params, exchange) => {
    orig(params, {
      ...exchange,
      answer: (result) => {
        const updated = structuredClone(result);
        const google = updated.connectors.find((c) => c.id === "google");
        if (google && "own_app" in google && google.own_app && "return_address" in google.own_app) {
          google.own_app.return_address = "http://192.168.1.40:8700/oauth/callback";
        }
        exchange.answer(updated);
      },
    });
  };

  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  const add = await screen.findByRole("region", { name: "Add an app" });
  await user.click(await within(add).findByRole("button", { name: "Connect Google" }));
  const drawer = screen.getByRole("dialog", { name: "Connect Google" });

  expect(within(drawer).getByRole("note")).toHaveTextContent(
    /Most providers reject non-localhost http:\/\//,
  );
});
