// Where Atlas stands over a new chat: an empty one leaves them the open page, and once there are
// words to read they stand beside its title, as on every other page.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { $openSky } from "../../src/renderer/store/open-sky";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { messageBox } from "./open-session";

const stand = () =>
  document.querySelector("[data-sheet] > [data-stand]")?.getAttribute("data-stand");
const rail = () => within(screen.getByRole("navigation", { name: "Atlas" }));

async function openNewChat(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await page.user.click(rail().getByRole("button", { name: "Start a new chat" }));
  await screen.findByRole("region", { name: "What should we work on?" });
  return { ...page, engine };
}

it("leaves an empty new chat's page to Atlas, who goes to its head as the first message is sent", async () => {
  const { engine } = await openNewChat();
  expect($openSky.get()).toBe("middle");
  expect(stand()).toBe("middle");

  fireEvent.change(messageBox(), { target: { value: "When does Acme renew?" } });
  expect(stand()).toBe("middle");
  fireEvent.keyDown(messageBox(), { key: "Enter" });
  const run = await engine.nextRun();
  await waitFor(() => expect(stand()).toBe("page"));
  expect($openSky.get()).toBeNull();
  act(() => run.complete());
  expect(stand()).toBe("page");
});

it("gives it back when the user leaves the chat unsent, and each page keeps its own", async () => {
  const { user } = await openNewChat();
  await railTo(user, "People");
  await waitFor(() => expect(stand()).toBe("page"));
  expect($openSky.get()).toBeNull();
  await railTo(user, "Home");
  await waitFor(() => expect(stand()).toBe("home"));
});

it("has one place for them, however many ask", async () => {
  await openNewChat();
  expect(document.querySelectorAll("[data-stand]")).toHaveLength(1);
});

it("a chat with words in it never asks", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
  const { user } = await openMainWindow({ engine });
  await user.click(await rail().findByRole("button", { name: "Acme" }));
  await screen.findByText("How is Acme doing?");
  expect(stand()).toBe("page");
  expect($openSky.get()).toBeNull();
});
