import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

it("explains an empty Create at the required title and clears the explanation when typed", async () => {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "user", address: "user@example.test", provider: "google" }];
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  await user.click(screen.getByRole("button", { name: "Set the time by hand" }));

  const form = within(screen.getByRole("form", { name: "New meeting" }));
  const title = form.getByRole("textbox", { name: "Title" });
  const create = form.getByRole("button", { name: "Create meeting" });
  expect(title).toBeRequired();

  await user.click(create);
  expect(form.getByRole("alert")).toHaveTextContent("Enter a meeting title.");
  expect(title).toHaveAccessibleDescription("Enter a meeting title.");
  expect(title).toBeInvalid();
  expect(engine.calendar.meetings).toHaveLength(0);

  await user.type(title, "Title check");
  expect(form.queryByText("Enter a meeting title.")).not.toBeInTheDocument();
  expect(title).not.toHaveAccessibleDescription();
  expect(title).toBeValid();

  await user.click(create);
  expect(engine.calendar.meetings.map((meeting) => meeting.title)).toEqual(["Title check"]);
});
