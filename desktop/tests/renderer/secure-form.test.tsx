// The Secure Form in a chat: a form with a secret field is a row under
// Atlas's reply ("Opens a secure form", Open), and Open shows its fields in a panel (a password as
// a hidden input) with Cancel and Submit; a form with no secret field shows its fields and Submit
// inline. Neither offers Do it on the screen; the panel's Cancel declines the form, and Escape only
// closes it. What the user types goes only on `secure_form.submit`, never into the chat, and the
// inputs are emptied once it is sent or the panel closes. A form that ended shrinks to its settled
// line.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import { expect, it } from "vitest";
import type { SecureForm } from "../../src/contract/generated";
import { ASKED_CARDS } from "../../src/renderer/api/asked-cards";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, openSessionPage } from "./open-session";

const PASSWORD = "correct-horse-battery-9";
const EMAIL = "dana@acme-widgets.example";
const STRAIGHT_IN =
  "What you type goes straight into the page on your cloud computer. Atlas never sees it.";

const LOGIN = (sessionId: string): Omit<SecureForm, "state" | "asked_at"> => ({
  id: "form-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  task_id: "task-1",
  origin: "https://app.acme-widgets.example",
  reason: "Sign in to Acme",
  fields: [
    { id: "username", label: "Email", kind: "username", secret: false },
    { id: "password", label: "Password", kind: "password", secret: true },
  ],
  login: true,
  submit_after_fill: false,
  code_only: false,
});

const CODE = (sessionId: string): Omit<SecureForm, "state" | "asked_at"> => ({
  ...LOGIN(sessionId),
  reason: "Enter your Acme code",
  fields: [{ id: "code", label: "Code", kind: "otp", secret: true }],
  login: false,
  submit_after_fill: true,
  code_only: true,
});

const PLAIN = (sessionId: string): Omit<SecureForm, "state" | "asked_at"> => ({
  ...LOGIN(sessionId),
  reason: "Enter your Acme account number",
  fields: [{ id: "account", label: "Account number", kind: "plain", secret: false }],
  login: false,
});

const SAVABLE = (sessionId: string): Omit<SecureForm, "state" | "asked_at"> => ({
  ...LOGIN(sessionId),
  savable: true,
  password_rules: "At least 12 characters, one number and one symbol.",
});

async function asked(engine: FakeEngine, form = LOGIN) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Sign in to Acme for me{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "request_user_form", {});
    run.toolComplete("call-1", "request_user_form", true, "Asked you to fill in a Secure Form.");
    engine.secureForms.ask(form(run.sessionId));
    run.complete("");
  });
  const name = form(run.sessionId).reason;
  const card = within(await screen.findByRole("region", { name }));
  return { ...opened, run, card };
}

async function panelOf(user: UserEvent, card: ReturnType<typeof within>, name = "Sign in to Acme") {
  await user.click(card.getByRole("button", { name: "Open" }));
  return within(await screen.findByRole("dialog", { name }));
}

async function settledAs(outcome: string) {
  await waitFor(() =>
    expect(
      within(screen.getByRole("region", { name: "Sign in to Acme" })).getByRole("status"),
    ).toHaveTextContent(outcome),
  );
}

it("a login is a row under Atlas's reply, and Open shows its fields in a panel", async () => {
  const { user, card } = await asked(new FakeEngine());

  expect(card.getByText("Sign in to Acme")).toBeVisible();
  expect(card.getByText("Opens a secure form")).toBeVisible();
  expect(card.queryByLabelText("Password")).toBeNull();
  expect(card.getAllByRole("button").map((key) => key.textContent)).toEqual(["Open"]);

  await user.click(card.getByRole("button", { name: "Open" }));

  const panel = within(await screen.findByRole("dialog", { name: "Sign in to Acme" }));
  expect(panel.getByText("app.acme-widgets.example")).toBeVisible();
  expect(panel.getByLabelText("Email")).toHaveAttribute("type", "text");
  expect(panel.getByLabelText("Password")).toHaveAttribute("type", "password");
  expect(
    panel.getByText("Never shown to Atlas. Filled directly into app.acme-widgets.example."),
  ).toBeVisible();
  expect(panel.getAllByRole("button").map((key) => key.textContent)).toEqual(["Cancel", "Submit"]);
  expect(panel.getByRole("button", { name: "Submit" })).toBeDisabled();
});

it("sends what the user typed on its own request only, empties the form and closes the panel", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);

  const panel = await panelOf(user, card);
  await user.type(panel.getByLabelText("Email"), EMAIL);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  await user.click(panel.getByRole("button", { name: "Submit" }));

  await waitFor(() =>
    expect(engine.secureForms.received).toEqual([
      { form_id: "form-1", values: { username: EMAIL, password: PASSWORD } },
    ]),
  );
  await settledAs("FilledSign in to Acme · Used once, not saved.");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByLabelText("Password")).toBeNull();
  expect((await engine.nextRun()).prompt).toBe("Filled in the form.");
  const elsewhere = engine.requests.filter((request) => request.method !== "secure_form.submit");
  expect(JSON.stringify(elsewhere)).not.toContain(PASSWORD);
  expect(document.body.innerHTML).not.toContain(PASSWORD);
  expect(JSON.stringify({ ...localStorage })).not.toContain(PASSWORD);
  expect(JSON.stringify({ ...sessionStorage })).not.toContain(PASSWORD);
});

it("Cancel ends the form: it reads Cancelled, nothing typed is sent, and Atlas carries on", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);

  const panel = await panelOf(user, card);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  await user.click(panel.getByRole("button", { name: "Cancel" }));

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await settledAs("Cancelled");
  const settled = within(screen.getByRole("region", { name: "Sign in to Acme" }));
  expect(settled.queryByRole("button", { name: "Open" })).toBeNull();
  expect(engine.requests.filter((request) => request.method === "secure_form.dismiss")).toEqual([
    expect.objectContaining({ params: { form_id: "form-1" } }),
  ]);
  expect((await engine.nextRun()).prompt).toBe("Not now.");
  expect(document.body.innerHTML).not.toContain(PASSWORD);
  expect(engine.secureForms.received).toEqual([]);
  expect(JSON.stringify(engine.requests)).not.toContain(PASSWORD);
});

it("Escape closes the panel and drops what was typed; the form still waits", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);

  const panel = await panelOf(user, card);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  await user.keyboard("{Escape}");

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(document.body.innerHTML).not.toContain(PASSWORD);
  expect(card.getByText("Opens a secure form")).toBeVisible();
  const again = await panelOf(user, card);
  expect(again.getByLabelText("Password")).toHaveValue("");
  expect(engine.requests.map((request) => request.method)).not.toContain("secure_form.dismiss");
  expect(JSON.stringify(engine.requests)).not.toContain(PASSWORD);
});

it("while a Submit is on its way, Cancel can't be pressed", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);

  const panel = await panelOf(user, card);
  await user.type(panel.getByLabelText("Email"), EMAIL);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  engine.answering = false;
  await user.click(panel.getByRole("button", { name: "Submit" }));

  await waitFor(() => expect(panel.getByRole("button", { name: "Cancel" })).toBeDisabled());
  expect(engine.requests.map((request) => request.method)).not.toContain("secure_form.dismiss");
});

it("empties the panel's fields as Submit sends them, before the engine answers", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);

  const panel = await panelOf(user, card);
  await user.type(panel.getByLabelText("Email"), EMAIL);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  engine.answering = false;
  await user.click(panel.getByRole("button", { name: "Submit" }));

  await waitFor(() =>
    expect(engine.requests.map((request) => request.method)).toContain("secure_form.submit"),
  );
  expect(panel.getByLabelText("Password")).toHaveValue("");
  expect(panel.getByLabelText("Email")).toHaveValue("");
});

it("a code alone opens in a panel that says it submits once filled", async () => {
  const { user, card } = await asked(new FakeEngine(), CODE);

  const panel = await panelOf(user, card, "Enter your Acme code");
  expect(panel.queryByText(STRAIGHT_IN)).toBeNull();
  expect(panel.getByText("Atlas submits it once it's filled in.")).toBeVisible();
  expect(panel.getByLabelText("Code")).toHaveAttribute("type", "password");
  expect(panel.getByLabelText("Code")).toHaveAttribute("autocomplete", "one-time-code");
});

it("a form with no secret field shows its fields and Submit inline", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine, PLAIN);

  expect(card.getByText(STRAIGHT_IN)).toBeVisible();
  expect(card.getAllByRole("button").map((key) => key.textContent)).toEqual(["Submit"]);
  await user.type(card.getByLabelText("Account number"), "AC-7781");
  await user.click(card.getByRole("button", { name: "Submit" }));

  await waitFor(() =>
    expect(engine.secureForms.received).toEqual([
      { form_id: "form-1", values: { account: "AC-7781" } },
    ]),
  );
});

it("a background run's form is the same row in Needs you, filled in its panel", async () => {
  const engine = new FakeEngine();
  const form: SecureForm = { ...LOGIN("job-invoices"), state: "waiting", asked_at: 1_800_000_000 };
  engine.secureForms.forms.push(structuredClone(form));
  atlasWork(
    engine,
    "invoices",
    { title: "Download Acme's invoices", needs_you: true, secure_forms: [form] },
    { status: "waiting", wait_reason: "answer" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  const card = within(await screen.findByRole("region", { name: "Sign in to Acme" }));
  expect(card.getByText(/Opens a secure form/)).toBeVisible();
  expect(screen.queryByRole("region", { name: /Question/ })).toBeNull();
  const panel = await panelOf(user, card);
  await user.type(panel.getByLabelText("Email"), EMAIL);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  await user.click(panel.getByRole("button", { name: "Submit" }));

  await waitFor(() =>
    expect(engine.secureForms.received).toEqual([
      { form_id: "form-1", values: { username: EMAIL, password: PASSWORD } },
    ]),
  );
  expect(document.body.innerHTML).not.toContain(PASSWORD);
});

it("a login offers Save to the Vault, ticked already, and its Submit saves it", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine, SAVABLE);

  const panel = await panelOf(user, card);
  expect(panel.getByRole("checkbox", { name: "Save to the Vault" })).toBeChecked();
  expect(panel.getByText("At least 12 characters, one number and one symbol.")).toBeVisible();
  await user.type(panel.getByLabelText("Email"), EMAIL);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  await user.click(panel.getByRole("button", { name: "Submit" }));

  await waitFor(() =>
    expect(engine.secureForms.received).toEqual([
      { form_id: "form-1", values: { username: EMAIL, password: PASSWORD }, saving: "vault" },
    ]),
  );
  await settledAs("FilledSign in to Acme · Saved to your Vault.");
});

it("unticking Save to the Vault fills the page and keeps nothing in the Vault", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine, SAVABLE);

  const panel = await panelOf(user, card);
  await user.click(panel.getByRole("checkbox", { name: "Save to the Vault" }));
  await user.type(panel.getByLabelText("Email"), EMAIL);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  await user.click(panel.getByRole("button", { name: "Submit" }));

  await waitFor(() =>
    expect(engine.secureForms.received).toEqual([
      { form_id: "form-1", values: { username: EMAIL, password: PASSWORD }, saving: "once" },
    ]),
  );
  await settledAs("FilledSign in to Acme · Used once, not saved.");
});

it("a form the Vault can't keep offers no choice and sends none", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine, CODE);

  const panel = await panelOf(user, card, "Enter your Acme code");
  expect(panel.queryByRole("checkbox")).toBeNull();
  await user.type(panel.getByLabelText("Code"), "481516");
  await user.click(panel.getByRole("button", { name: "Submit" }));

  await waitFor(() =>
    expect(engine.secureForms.received).toEqual([
      { form_id: "form-1", values: { code: "481516" } },
    ]),
  );
});

it("an unanswered code fill says so in its panel, and its Cancel ends the form", async () => {
  const engine = new FakeEngine();
  engine.secureForms.uncertainSubmission = true;
  const { user, card } = await asked(engine, CODE);

  const panel = await panelOf(user, card, "Enter your Acme code");
  await user.type(panel.getByLabelText("Code"), "481516");
  await user.click(panel.getByRole("button", { name: "Submit" }));

  const unknown = "The fill outcome is unknown. The code may already have been submitted.";
  expect(await panel.findByText(unknown)).toBeVisible();
  expect(panel.queryByLabelText("Code")).toBeNull();
  expect(panel.getAllByRole("button").map((key) => key.textContent)).toEqual(["Cancel"]);
  await user.click(panel.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await waitFor(() =>
    expect(
      within(screen.getByRole("region", { name: "Enter your Acme code" })).getByRole("status"),
    ).toHaveTextContent("Cancelled"),
  );
  expect(engine.requests.map((request) => request.method)).toContain("secure_form.dismiss");
  expect(engine.secureForms.received).toHaveLength(1);
});

it("an uncertain background form stays in Needs you and says the page may hold the values", async () => {
  const engine = new FakeEngine();
  const form: SecureForm = {
    ...LOGIN("job-invoices"),
    state: "uncertain",
    asked_at: 1_800_000_000,
  };
  engine.secureForms.forms.push(structuredClone(form));
  atlasWork(
    engine,
    "invoices",
    { title: "Download Acme's invoices", needs_you: true, secure_forms: [form] },
    { status: "waiting", wait_reason: "answer" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  const unknown = "The fill outcome is unknown. The page may already hold what you typed.";
  const card = within(await screen.findByRole("region", { name: "Sign in to Acme" }));
  expect(card.getByText(new RegExp(unknown))).toBeVisible();
  expect(screen.queryByRole("region", { name: /Question/ })).toBeNull();
  const panel = await panelOf(user, card);
  expect(panel.getByText(unknown)).toBeVisible();
  expect(panel.queryByLabelText("Password")).toBeNull();
  expect(panel.getAllByRole("button").map((key) => key.textContent)).toEqual(["Cancel"]);
});

async function signInWaits(engine: FakeEngine, state: SecureForm["state"], taskId = "invoices") {
  const form: SecureForm = {
    ...LOGIN("job-invoices"),
    task_id: taskId,
    state,
    asked_at: 1_800_000_000,
  };
  engine.secureForms.forms.push(structuredClone(form));
  atlasWork(
    engine,
    "invoices",
    { title: "Sign in to Acme for the invoices", needs_you: true, secure_forms: [form] },
    { status: "waiting", wait_reason: "answer" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: "Sign in to Acme" }));
  return { user, card };
}

it("a background form's work offers Stop beside Not now, and Stop stops the form's task", async () => {
  const engine = new FakeEngine();
  const { user, card } = await signInWaits(engine, "waiting");

  expect(card.getAllByRole("button").map((key) => key.textContent)).toEqual([
    "Not now",
    "Stop",
    "Open",
  ]);
  await user.click(card.getByRole("button", { name: "Stop" }));

  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.stop")?.params).toEqual({
      task_id: "invoices",
    }),
  );
  expect(engine.calls).not.toContain("execution.attention");
  expect(engine.tasks.get("invoices")?.status).toBe("stopped");
});

it("Cancel on Needs you ends the form, and its row leaves as its work carries on", async () => {
  const engine = new FakeEngine();
  const { user, card } = await signInWaits(engine, "waiting");

  const panel = await panelOf(user, card);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  await user.click(panel.getByRole("button", { name: "Cancel" }));

  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "secure_form.dismiss")?.params).toEqual({
      form_id: "form-1",
    }),
  );
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sign in to Acme" })).toBeNull());
  expect(engine.secureForms.received).toEqual([]);
  expect(JSON.stringify(engine.requests)).not.toContain(PASSWORD);
});

it("while its fill runs, the form's work can still be stopped", async () => {
  const engine = new FakeEngine();
  const { user, card } = await signInWaits(engine, "uncertain");

  await user.click(card.getByRole("button", { name: "Stop" }));

  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.stop")?.params).toEqual({
      task_id: "invoices",
    }),
  );
});

it("a Stop the engine doesn't take says so on the row", async () => {
  const engine = new FakeEngine();
  const { user, card } = await signInWaits(engine, "waiting", "gone");

  await user.click(card.getByRole("button", { name: "Stop" }));

  expect(await card.findByText("Atlas couldn't stop this work. It stays as it was.")).toBeVisible();
});

it("refreshes an open form after an engine restart reveals an unfinished submission", async () => {
  const engine = new FakeEngine();
  await asked(engine, CODE);

  await engineDoes(() => {
    const form = engine.secureForms.forms[0];
    if (!form) throw new Error("The form was not asked.");
    form.state = "uncertain";
    engine.restart();
  });

  expect(
    await screen.findByText(
      "The fill outcome is unknown. The code may already have been submitted.",
    ),
  ).toBeVisible();
  const card = within(screen.getByRole("region", { name: "Enter your Acme code" }));
  expect(card.queryByText("Opens a secure form")).toBeNull();
});

it("pressing Escape in an open Secure Form dialog during a running turn closes the dialog without stopping the turn", async () => {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Sign in to Acme for me{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "request_user_form", {});
    engine.secureForms.ask(LOGIN(run.sessionId));
    run.delta("Waiting on your form.");
  });
  const card = within(await screen.findByRole("region", { name: "Sign in to Acme" }));
  const panel = await panelOf(opened.user, card);
  panel.getByRole("button", { name: "Cancel" }).focus();

  await opened.user.keyboard("{Escape}");

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(engine.calls).not.toContain("session.interrupt");
});

it("an uncertain inline non-secret form renders Cancel and lets the user dismiss it", async () => {
  const engine = new FakeEngine();
  engine.secureForms.uncertainSubmission = true;
  const { user, card } = await asked(engine, PLAIN);

  await user.type(card.getByLabelText("Account number"), "AC-7781");
  await user.click(card.getByRole("button", { name: "Submit" }));

  const unknown = "The fill outcome is unknown. The page may already hold what you typed.";
  expect(await card.findByText(unknown)).toBeVisible();
  await user.click(card.getByRole("button", { name: "Cancel" }));

  await waitFor(() =>
    expect(
      within(screen.getByRole("region", { name: "Enter your Acme account number" })).getByRole(
        "status",
      ),
    ).toHaveTextContent("Cancelled"),
  );
  expect(engine.requests.map((request) => request.method)).toContain("secure_form.dismiss");
});

it("an uncertain background inline non-secret form offers Not now, Stop and Cancel on Needs you", async () => {
  const engine = new FakeEngine();
  const form: SecureForm = {
    ...PLAIN("job-invoices"),
    task_id: "invoices",
    state: "uncertain",
    asked_at: 1_800_000_000,
  };
  engine.secureForms.forms.push(structuredClone(form));
  atlasWork(
    engine,
    "invoices",
    { title: "Fill Acme account number", needs_you: true, secure_forms: [form] },
    { status: "waiting", wait_reason: "answer" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  const card = within(
    await screen.findByRole("region", { name: "Enter your Acme account number" }),
  );
  expect(
    card
      .getAllByRole("button")
      .map((key) => key.textContent)
      .filter(Boolean),
  ).toEqual(["Not now", "Stop", "Cancel"]);
});

it("ASKED_CARDS.secure_form treats uncertain forms as still asking", () => {
  const uncertain: SecureForm = {
    ...LOGIN("s1"),
    state: "uncertain",
    asked_at: 1_800_000_000,
  };
  expect(ASKED_CARDS.secure_form.asking(uncertain)).toBe(true);
});

it("keeps the dialog open on Escape or backdrop click while Submit is in flight, shows any failure, then allows Escape", async () => {
  const engine = new FakeEngine();
  let finishSubmit: (() => void) | null = null;
  engine.handlers["secure_form.submit"] = (_params, { refuse }) => {
    finishSubmit = () =>
      refuse({ code: -32603, message: "The browser could not fill the page right now." });
  };
  const { user, card } = await asked(engine);

  const panel = await panelOf(user, card);
  await user.type(panel.getByLabelText("Email"), EMAIL);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  await user.click(panel.getByRole("button", { name: "Submit" }));

  await waitFor(() => expect(finishSubmit).not.toBeNull());
  await user.keyboard("{Escape}");
  const dialog = screen.getByRole("dialog", { name: "Sign in to Acme" });
  expect(dialog).toBeVisible();
  const backdrop = dialog.previousElementSibling;
  expect(backdrop).not.toBeNull();
  fireEvent.pointerDown(backdrop as Element);
  fireEvent.click(backdrop as Element);
  expect(screen.getByRole("dialog", { name: "Sign in to Acme" })).toBeVisible();
  expect(engine.requests.filter((request) => request.method === "secure_form.submit")).toHaveLength(
    1,
  );

  await engineDoes(() => finishSubmit?.());

  expect(
    await within(screen.getByRole("dialog", { name: "Sign in to Acme" })).findByText(
      "The browser could not fill the page right now.",
    ),
  ).toBeVisible();
  expect(engine.requests.filter((request) => request.method === "secure_form.submit")).toHaveLength(
    1,
  );

  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("keeps the dialog open and locks inputs and Enter submit while Cancel is in flight", async () => {
  const engine = new FakeEngine();
  const originalDismiss = engine.handlers["secure_form.dismiss"];
  let finishDismiss: (() => void) | null = null;
  engine.handlers["secure_form.dismiss"] = (params, exchange) => {
    finishDismiss = () => originalDismiss(params, exchange);
  };
  const { user, card } = await asked(engine, SAVABLE);

  const panel = await panelOf(user, card);
  await user.type(panel.getByLabelText("Email"), EMAIL);
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  await user.click(panel.getByRole("button", { name: "Cancel" }));

  await waitFor(() => expect(finishDismiss).not.toBeNull());
  expect(panel.getByLabelText("Email")).toBeDisabled();
  expect(panel.getByLabelText("Password")).toBeDisabled();
  expect(panel.getByRole("checkbox", { name: "Save to the Vault" })).toBeDisabled();

  const form = panel.getByLabelText("Email").closest("form");
  expect(form).not.toBeNull();
  fireEvent.submit(form as HTMLFormElement);
  expect(engine.requests.filter((request) => request.method === "secure_form.submit")).toHaveLength(
    0,
  );

  await user.keyboard("{Escape}");
  expect(screen.getByRole("dialog", { name: "Sign in to Acme" })).toBeVisible();

  await engineDoes(() => finishDismiss?.());
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("pre-fills non-secret default_value, ignores secret default_value, and lets the user edit or submit", async () => {
  const engine = new FakeEngine();
  const prefilled = (sessionId: string): Omit<SecureForm, "state" | "asked_at"> => ({
    ...LOGIN(sessionId),
    fields: [
      { id: "username", label: "Email", kind: "username", secret: false, default_value: EMAIL },
      {
        id: "password",
        label: "Password",
        kind: "password",
        secret: true,
        default_value: "must-not-prefill",
      },
    ],
  });
  const { user, card } = await asked(engine, prefilled);

  const panel = await panelOf(user, card);
  expect(panel.getByLabelText("Email")).toHaveValue(EMAIL);
  expect(panel.getByLabelText("Password")).toHaveValue("");
  expect(panel.getByRole("button", { name: "Submit" })).toBeDisabled();

  await user.clear(panel.getByLabelText("Email"));
  await user.type(panel.getByLabelText("Email"), "alex@acme-widgets.example");
  await user.type(panel.getByLabelText("Password"), PASSWORD);
  expect(panel.getByRole("button", { name: "Submit" })).toBeEnabled();
  await user.click(panel.getByRole("button", { name: "Submit" }));

  await waitFor(() =>
    expect(engine.secureForms.received).toEqual([
      {
        form_id: "form-1",
        values: { username: "alex@acme-widgets.example", password: PASSWORD },
      },
    ]),
  );
});
