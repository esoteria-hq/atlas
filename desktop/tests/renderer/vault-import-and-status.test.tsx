// Settings › Vault: Vault key health/backup card and local CSV password import.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

async function openVault(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Vault",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Vault" }));
  return { ...page, engine, section };
}

describe("Settings › Vault key status & CSV import", () => {
  it("shows Vault key health, source, fingerprint, and copies the local backup command", async () => {
    const engine = new FakeEngine();
    engine.vault.statusOverride = {
      available: true,
      source: "keychain",
      key_fingerprint: "9f8e7d6c5b4a",
      sealed_entries: 3,
      unreadable_entries: 0,
      sealed_files: 2,
      backup_command: "security find-generic-password -s ai.esoteria.atlas -a ATLAS_VAULT_KEY -w",
    };
    const { user, section } = await openVault(engine);
    expect(await section.findByText("Unlocked")).toBeInTheDocument();
    expect(section.getByText("macOS login Keychain")).toBeInTheDocument();
    expect(section.getByText("Key fingerprint: 9f8e7d6c5b4a")).toBeInTheDocument();
    expect(section.getByText("3 Vault items and 2 sealed credential files.")).toBeInTheDocument();

    await user.click(section.getByRole("button", { name: "Copy command" }));
    expect(await navigator.clipboard.readText()).toBe(
      "security find-generic-password -s ai.esoteria.atlas -a ATLAS_VAULT_KEY -w",
    );
    expect(section.getByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("shows Needs attention when Vault entries are unreadable", async () => {
    const engine = new FakeEngine();
    engine.vault.statusOverride = {
      available: true,
      source: "key_file",
      key_fingerprint: "112233445566",
      sealed_entries: 2,
      unreadable_entries: 1,
      sealed_files: 1,
      backup_command: null,
    };

    const { section } = await openVault(engine);
    expect(await section.findByText("Needs attention")).toBeInTheDocument();
    expect(section.getByText("1 Vault items could not open with this key.")).toBeInTheDocument();
    expect(section.queryByRole("button", { name: "Copy command" })).toBeNull();
  });

  it("imports valid non-duplicate logins from a local CSV without rendering passwords", async () => {
    const engine = new FakeEngine();
    engine.vault.addLogin({
      sites: ["https://existing.example"],
      username: "dana@acme.com",
      password: "existing-password-0",
      nickname: "Existing",
      hint: "",
    });
    const { user, section } = await openVault(engine);

    await user.click(await section.findByRole("button", { name: "Import CSV" }));
    const drawer = within(await screen.findByRole("dialog", { name: "Import logins from CSV" }));
    const csvText = [
      "name,url,username,password,notes",
      "Existing dup,https://existing.example/login,dana@acme.com,dup-secret-1,skip",
      "Linear,https://linear.app/signin,dana@acme.com,linear-secret-42,Issue tracker",
      "Broken row,not-a-site,dana@acme.com,broken-secret-99,skip",
    ].join("\n");
    const file = new File([csvText], "passwords.csv", { type: "text/csv" });

    await user.upload(drawer.getByLabelText("CSV file"), file);

    expect(await drawer.findByText("1 ready · 1 already in Vault · 1 skipped")).toBeInTheDocument();
    const list = within(drawer.getByRole("list", { name: "Logins ready to import" }));
    expect(list.getByText("Linear")).toBeInTheDocument();
    expect(list.getByText("linear.app · dana@acme.com")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent("linear-secret-42");

    await user.click(drawer.getByRole("button", { name: "Import 1 login" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(engine.vault.entries).toHaveLength(2));

    const imported = engine.vault.entries.find((entry) => entry.login?.nickname === "Linear");
    expect(imported?.login).toEqual({
      sites: ["https://linear.app"],
      username: "dana@acme.com",
      nickname: "Linear",
      hint: "Issue tracker",
      created_by: "user",
    });
    expect(engine.vault.passwords.get(imported?.id ?? "")).toBe("linear-secret-42");
  });

  it("saves an authenticator key on a login and copies its current 2FA code", async () => {
    const { user, engine, section } = await openVault();
    await user.click(await section.findByRole("button", { name: "Add a login" }));
    const drawer = within(await screen.findByRole("dialog", { name: "New login" }));
    await user.type(drawer.getByRole("textbox", { name: "Sites" }), "github.com");
    await user.type(drawer.getByRole("textbox", { name: "Username" }), "octo@example.com");
    await user.type(drawer.getByLabelText("Password"), "correct-horse-9");
    await user.type(drawer.getByLabelText("Authenticator key (2FA)"), "JBSWY3DPEHPK3PXP");
    await user.click(drawer.getByRole("button", { name: "Save" }));

    const row = within(await section.findByRole("listitem", { name: "github.com" }));
    expect(document.body).not.toHaveTextContent("JBSWY3DPEHPK3PXP");
    await user.click(row.getByRole("button", { name: "2FA code" }));
    expect(await row.findByText("2FA code: 482 910 (24s)")).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe("482910");
    expect(engine.vault.totpSecrets.size).toBe(1);
  });

  it("exports and restores an encrypted Vault backup from the Vault key card", async () => {
    const engine = new FakeEngine();
    engine.vault.addLogin({
      sites: ["https://acme.com"],
      username: "dana@acme.com",
      password: "backup-secret-1",
      nickname: "Acme",
      hint: "",
    });
    const { user, section } = await openVault(engine);

    await user.click(await section.findByRole("button", { name: "Export backup" }));
    const exportDialog = within(
      await screen.findByRole("dialog", { name: "Export encrypted Vault backup" }),
    );
    fireEvent.change(exportDialog.getByLabelText("Backup passphrase"), {
      target: { value: "super-secret-passphrase" },
    });
    fireEvent.change(exportDialog.getByLabelText("Confirm passphrase"), {
      target: { value: "super-secret-passphrase" },
    });
    await user.click(exportDialog.getByRole("button", { name: "Download backup" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    const [bundle] = [...engine.vault.backups.keys()];
    expect(bundle).toBeTruthy();
    engine.vault.entries = [];

    await user.click(section.getByRole("button", { name: "Restore backup" }));
    const restoreDialog = within(
      await screen.findByRole("dialog", { name: "Restore encrypted Vault backup" }),
    );
    const file = new File([bundle ?? ""], "atlas-vault-backup.json", { type: "application/json" });
    await user.upload(restoreDialog.getByLabelText("Backup file"), file);
    fireEvent.change(restoreDialog.getByLabelText("Backup passphrase"), {
      target: { value: "super-secret-passphrase" },
    });
    await user.click(restoreDialog.getByRole("button", { name: "Restore backup" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    expect(await section.findByRole("listitem", { name: "Acme" })).toBeInTheDocument();
  });
});
