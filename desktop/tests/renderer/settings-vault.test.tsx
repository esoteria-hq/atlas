// Settings › Vault: the user's saved contact details and website logins.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const MOM = {
  label: "Mom",
  name: "Asha Rao",
  addresses: ["12 Lake Road, Pune 411001"],
  phones: ["+91 98200 12345"],
  hint: "Gifts and flowers",
};

async function openVault(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Privacy and vault",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Vault" }));
  return { ...page, engine, section };
}

async function openVaultDetails(engine = new FakeEngine()) {
  const ctx = await openVault(engine);
  await ctx.user.click(ctx.section.getByRole("radio", { name: /^Details/ }));
  return ctx;
}

describe("Settings › Vault", () => {
  it("lists each saved contact with its details and its When to use line", async () => {
    const engine = new FakeEngine();
    engine.vault.add(MOM);
    const { section } = await openVaultDetails(engine);

    const mom = await section.findByRole("listitem", { name: "Mom" });
    expect(mom).toHaveTextContent("Asha Rao");
    expect(mom).toHaveTextContent("12 Lake Road, Pune 411001");
    expect(mom).toHaveTextContent("+91 98200 12345");
    expect(mom).toHaveTextContent("When to use: Gifts and flowers");
  });

  it("adds an entry the user types, one address, phone or email a line", async () => {
    const { user, engine, section } = await openVaultDetails();
    await user.click(await section.findByRole("button", { name: "Add an entry" }));
    const drawer = within(await screen.findByRole("dialog", { name: "New Vault entry" }));

    await user.type(drawer.getByRole("textbox", { name: "Label" }), "Home");
    await user.type(drawer.getByRole("textbox", { name: "Name" }), "Priya Raman");
    await user.type(
      drawer.getByRole("textbox", { name: "Addresses" }),
      "221B Baker Street{Enter}10 Downing Street",
    );
    await user.type(drawer.getByRole("textbox", { name: "Emails" }), "priya@example.org");
    await user.type(drawer.getByRole("textbox", { name: "When to use" }), "Weekend deliveries");
    await user.click(drawer.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(engine.vault.entries.map((entry) => entry.contact)).toEqual([
        {
          label: "Home",
          name: "Priya Raman",
          addresses: ["221B Baker Street", "10 Downing Street"],
          phones: [],
          emails: ["priya@example.org"],
          hint: "Weekend deliveries",
          nickname: "",
        },
      ]),
    );
    expect(await section.findByRole("listitem", { name: "Home" })).toHaveTextContent(
      "10 Downing Street",
    );
  });

  it("edits an entry, clearing a field the user empties", async () => {
    const engine = new FakeEngine();
    engine.vault.add(MOM);
    const { user, section } = await openVaultDetails(engine);
    const mom = within(await section.findByRole("listitem", { name: "Mom" }));
    await user.click(mom.getByRole("button", { name: "Edit" }));
    const drawer = within(await screen.findByRole("dialog", { name: "Edit Mom" }));

    await user.clear(drawer.getByRole("textbox", { name: "Phones" }));
    await user.type(drawer.getByRole("textbox", { name: "Emails" }), "asha@example.com");
    await user.click(drawer.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(engine.vault.entries[0]?.contact?.phones).toEqual([]));
    expect(engine.vault.entries[0]?.contact?.emails).toEqual(["asha@example.com"]);
    expect(engine.vault.entries[0]?.contact?.addresses).toEqual(["12 Lake Road, Pune 411001"]);
  });

  it("saves an entry once when the engine restarted before its answer came, however often Save is pressed", async () => {
    const { user, engine, section } = await openVaultDetails();
    const office = async () => {
      await user.click(await section.findByRole("button", { name: "Add an entry" }));
      const drawer = within(await screen.findByRole("dialog", { name: "New Vault entry" }));
      await user.type(drawer.getByRole("textbox", { name: "Label" }), "Office");
      await user.type(drawer.getByRole("textbox", { name: "Name" }), "Sam Roe");
      return drawer;
    };
    const save = engine.handlers["vault.save"];
    engine.handlers["vault.save"] = (params, exchange) => {
      engine.handlers["vault.save"] = save;
      save(params, {
        ...exchange,
        answer: (result) => {
          exchange.answer(result);
          engine.restart();
        },
      });
    };
    const drawer = await office();
    await user.click(drawer.getByRole("button", { name: "Save" }));
    expect(
      await section.findByRole("listitem", { name: "Office", hidden: true }, { timeout: 5000 }),
    ).toHaveTextContent("Sam Roe");
    const notSaved = () => screen.queryAllByText("Atlas could not save that. Nothing changed.");
    const before = notSaved().length;

    await user.click(drawer.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Saved Office in your Vault.")).toBeInTheDocument();
    expect(notSaved().length).toBeLessThanOrEqual(before);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await user.click((await office()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(engine.vault.entries.map((entry) => entry.contact?.label)).toEqual(["Office"]);
  });

  it("removes an entry only once the user confirms", async () => {
    const engine = new FakeEngine();
    engine.vault.add(MOM);
    const { user, section } = await openVaultDetails(engine);
    const mom = within(await section.findByRole("listitem", { name: "Mom" }));

    await user.click(mom.getByRole("button", { name: "Remove" }));
    const confirm = within(await screen.findByRole("dialog", { name: "Remove Mom?" }));
    await user.click(confirm.getByRole("button", { name: "Keep it" }));
    expect(engine.vault.entries).toHaveLength(1);

    await user.click(mom.getByRole("button", { name: "Remove" }));
    await user.click(
      within(await screen.findByRole("dialog", { name: "Remove Mom?" })).getByRole("button", {
        name: "Remove",
      }),
    );
    await waitFor(() => expect(engine.vault.entries).toEqual([]));
    await waitFor(() => expect(section.queryByRole("listitem", { name: "Mom" })).toBeNull());
  });

  it("says Atlas can't tell whether a remove a restart cut off went through, never that nothing changed", async () => {
    const engine = new FakeEngine();
    engine.vault.add(MOM);
    const { user, section } = await openVaultDetails(engine);
    const remove = engine.handlers["vault.delete"];
    engine.handlers["vault.delete"] = () => {
      engine.handlers["vault.delete"] = remove;
      engine.restart();
    };
    const mom = within(await section.findByRole("listitem", { name: "Mom" }));
    await user.click(mom.getByRole("button", { name: "Remove" }));
    const confirm = within(await screen.findByRole("dialog", { name: "Remove Mom?" }));
    await user.click(confirm.getByRole("button", { name: "Remove" }));
    const [cut] = engine.requestKeys.sent.filter(({ method }) => method === "vault.delete");
    await waitFor(() =>
      expect(
        engine.requests.some(
          ({ method, params }) =>
            method === "request.status" &&
            (params as { request_key: string }).request_key === cut?.key,
        ),
      ).toBe(true),
    );

    await user.click(confirm.getByRole("button", { name: "Remove" }));

    expect(
      await screen.findByText(
        "Atlas stopped before it could say whether this went through. Check before asking again.",
      ),
    ).toBeInTheDocument();
  });

  it("lists an entry Atlas can't open beside the rest, and removes it", async () => {
    const engine = new FakeEngine();
    engine.vault.add(MOM);
    engine.vault.addUnreadable("login");
    const { user, section } = await openVault(engine);

    const spoiled = within(await section.findByRole("listitem", { name: "Unreadable login" }));
    expect(spoiled.queryByRole("button", { name: "Edit" })).toBeNull();
    await user.click(spoiled.getByRole("button", { name: "Remove" }));
    await user.click(
      within(
        await screen.findByRole("dialog", { name: "Remove this unreadable login?" }),
      ).getByRole("button", { name: "Remove" }),
    );

    await waitFor(() =>
      expect(engine.vault.entries.map((entry) => entry.contact?.label)).toEqual(["Mom"]),
    );
  });

  it("says why when Atlas can't open the Vault", async () => {
    const engine = new FakeEngine();
    engine.vault.unavailable = "The Vault isn't set up on this Atlas yet.";
    const { section } = await openVault(engine);

    expect(
      await section.findByText("The Vault isn't set up on this Atlas yet."),
    ).toBeInTheDocument();
    expect(section.queryByRole("button", { name: "Add an entry" })).toBeNull();
  });
});

const ACME = {
  sites: ["acme.com", "https://app.acme.com/login"],
  username: "dana@acme.com",
  password: "correct-horse-battery-9",
  nickname: "Acme work",
  hint: "Work login",
};

describe("Settings › Vault logins", () => {
  afterEach(() => vi.restoreAllMocks());

  it("lists a login with its sites, username and When to use line, its password hidden", async () => {
    const engine = new FakeEngine();
    engine.vault.addLogin(ACME);
    const { section } = await openVault(engine);

    const login = await section.findByRole("listitem", { name: "Acme work" });
    expect(login).toHaveTextContent("https://acme.com");
    expect(login).toHaveTextContent("https://app.acme.com");
    expect(login).toHaveTextContent("dana@acme.com");
    expect(login).toHaveTextContent("When to use: Work login");
    expect(login).not.toHaveTextContent(ACME.password);
  });

  it("shows a saved password to no one: it stays hidden, with nothing to show or copy it", async () => {
    const logged = (["log", "info", "warn", "error", "debug"] as const).map((level) =>
      vi.spyOn(console, level),
    );
    const engine = new FakeEngine();
    engine.vault.addLogin(ACME);
    const { section } = await openVault(engine);
    const login = within(await section.findByRole("listitem", { name: "Acme work" }));

    expect(login.getByLabelText("Saved password, hidden")).toHaveTextContent("••••••••");
    expect(login.getAllByRole("button").map((button) => button.textContent)).toEqual([
      "Edit",
      "Remove",
    ]);
    expect(document.body).not.toHaveTextContent(ACME.password);
    for (const spy of logged)
      for (const call of spy.mock.calls) expect(JSON.stringify(call)).not.toContain(ACME.password);
  });

  it("adds a login the user types, its sites one a line", async () => {
    const { user, engine, section } = await openVault();
    await user.click(await section.findByRole("button", { name: "Add a login" }));
    const drawer = within(await screen.findByRole("dialog", { name: "New login" }));
    const save = drawer.getByRole("button", { name: "Save" });

    await user.type(drawer.getByRole("textbox", { name: "Website" }), "acme.com");
    // What few logins need waits behind More.
    expect(drawer.getByLabelText("When to use")).not.toBeVisible();
    await user.click(drawer.getByText("More"));
    await user.type(drawer.getByRole("textbox", { name: "Other sites" }), "app.acme.com");
    await user.type(drawer.getByRole("textbox", { name: "Username" }), ACME.username);
    expect(save).toBeDisabled();
    await user.type(drawer.getByLabelText("Password"), ACME.password);
    await user.type(drawer.getByRole("textbox", { name: "When to use" }), "Work login");
    await user.click(save);

    await waitFor(() =>
      expect(engine.vault.entries.map((entry) => entry.login)).toEqual([
        {
          sites: ["https://acme.com", "https://app.acme.com"],
          username: ACME.username,
          nickname: "",
          hint: "Work login",
          created_by: "user",
        },
      ]),
    );
    expect(engine.vault.passwords.get(engine.vault.entries[0]?.id ?? "")).toBe(ACME.password);
    expect(await section.findByRole("listitem", { name: "acme.com" })).toHaveTextContent(
      ACME.username,
    );
  });

  it("changes a login's password, and keeps it when the new password is left empty", async () => {
    const engine = new FakeEngine();
    const saved = engine.vault.addLogin(ACME);
    const { user, section } = await openVault(engine);
    const login = within(await section.findByRole("listitem", { name: "Acme work" }));

    await user.click(login.getByRole("button", { name: "Edit" }));
    let drawer = within(await screen.findByRole("dialog", { name: "Edit Acme work" }));
    await user.click(drawer.getByText("More"));
    await user.clear(drawer.getByRole("textbox", { name: "When to use" }));
    await user.type(drawer.getByRole("textbox", { name: "When to use" }), "Main login");
    await user.click(drawer.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(engine.vault.entries[0]?.login?.hint).toBe("Main login"));
    expect(engine.vault.passwords.get(saved.id)).toBe(ACME.password);

    await user.click(login.getByRole("button", { name: "Edit" }));
    drawer = within(await screen.findByRole("dialog", { name: "Edit Acme work" }));
    await user.type(drawer.getByLabelText("New password"), "n3w-horse-battery");
    await user.click(drawer.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(engine.vault.passwords.get(saved.id)).toBe("n3w-horse-battery"));
    expect(login.getByLabelText("Saved password, hidden")).toHaveTextContent("••••••••");
  });

  it("removes a login only once the user confirms", async () => {
    const engine = new FakeEngine();
    engine.vault.addLogin(ACME);
    const { user, section } = await openVault(engine);
    const login = within(await section.findByRole("listitem", { name: "Acme work" }));

    await user.click(login.getByRole("button", { name: "Remove" }));
    await user.click(
      within(await screen.findByRole("dialog", { name: "Remove Acme work?" })).getByRole("button", {
        name: "Remove",
      }),
    );

    await waitFor(() => expect(engine.vault.entries).toEqual([]));
    expect(engine.vault.passwords.size).toBe(0);
  });

  it("lets the user reveal a newly typed password and generate a strong password", async () => {
    const { user, engine, section } = await openVault();
    await user.click(await section.findByRole("button", { name: "Add a login" }));
    const drawer = within(await screen.findByRole("dialog", { name: "New login" }));

    await user.type(drawer.getByRole("textbox", { name: "Website" }), "example.com");
    await user.type(drawer.getByRole("textbox", { name: "Username" }), "dana@example.com");
    const pw = drawer.getByLabelText("Password");
    expect(pw).toHaveAttribute("type", "password");

    await user.click(drawer.getByRole("button", { name: "Show password" }));
    expect(pw).toHaveAttribute("type", "text");

    await user.click(drawer.getByRole("button", { name: "Generate password" }));
    const generated = (pw as HTMLInputElement).value;
    expect(generated.length).toBeGreaterThanOrEqual(20);

    await user.click(drawer.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(engine.vault.entries).toHaveLength(1));
    expect(engine.vault.passwords.get(engine.vault.entries[0]?.id ?? "")).toBe(generated);
  });
});
