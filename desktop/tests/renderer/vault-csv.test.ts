// Pure client-side CSV password export parsing for Settings › Vault.
import { describe, expect, it } from "vitest";
import type { VaultEntry } from "../../src/contract/generated";
import { parseCsvRows, parsePasswordCsv } from "../../src/renderer/app/settings/vault-csv";

function existingLogin(sites: string[], username: string): VaultEntry {
  return {
    id: `v-${username}`,
    kind: "login",
    contact: null,
    login: { sites, username, nickname: "", hint: "", created_by: "user" },
    unreadable: false,
    created_at: 1_700_000_000,
    updated_at: 1_700_000_000,
  };
}

describe("parseCsvRows", () => {
  it("handles UTF-8 BOM, CRLF, escaped quotes, and multiline quoted fields", () => {
    const csv =
      '\uFEFFname,url,username,password,note\r\n"Acme, ""HQ""",https://acme.com,a@b.co,"p""w","line1\nline2"\r\n\r\n';
    expect(parseCsvRows(csv)).toEqual([
      ["name", "url", "username", "password", "note"],
      ['Acme, "HQ"', "https://acme.com", "a@b.co", 'p"w', "line1\nline2"],
    ]);
  });
});

describe("parsePasswordCsv", () => {
  it("parses Chrome / Edge / Safari / 1Password / Bitwarden / Firefox / LastPass column names", () => {
    const bitwarden = [
      "folder,favorite,type,name,notes,fields,reprompt,login_uri,login_username,login_password,login_totp",
      ",0,login,GitHub,Main repo,,0,https://github.com/login,octo@example.com,gh-secret-1,JBSWY3DPEHPK3PXP",
    ].join("\n");
    const firefox = [
      "url,username,password,httpRealm,formActionOrigin,guid,timeCreated",
      "https://linear.app/signin,dev@example.com,lin-secret-2,,,,",
    ].join("\n");
    const lastpass = [
      "url,username,password,totp,extra,name,grouping,fav",
      "example.org/login,sam@example.org,lp-secret-3,,Work notes,Example,Work,0",
    ].join("\n");

    expect(parsePasswordCsv(bitwarden, []).ready).toEqual([
      {
        site: "https://github.com",
        origin: "https://github.com",
        username: "octo@example.com",
        password: "gh-secret-1",
        totpSecret: "JBSWY3DPEHPK3PXP",
        nickname: "GitHub",
        hint: "Main repo",
      },
    ]);
    expect(parsePasswordCsv(firefox, []).ready[0]?.origin).toBe("https://linear.app");
    expect(parsePasswordCsv(lastpass, []).ready[0]).toEqual({
      site: "https://example.org",
      origin: "https://example.org",
      username: "sam@example.org",
      password: "lp-secret-3",
      totpSecret: "",
      nickname: "Example",
      hint: "Work notes",
    });
  });

  it("deduplicates against existing Vault logins and within the CSV, and skips invalid rows", () => {
    const csv = [
      "Title,Website,Username,Password,Notes",
      "Acme existing,https://acme.com/signin,DANA@ACME.COM,old-pw,dup of vault",
      "Stripe,https://dashboard.stripe.com/login,dana@acme.com,stripe-pw-1,Billing",
      "Stripe dup,https://dashboard.stripe.com/other,dana@acme.com,stripe-pw-2,dup in csv",
      "Missing pass,https://notion.so,dana@acme.com,,no password",
      "Bad url,not-a-url,dana@acme.com,pw-3,bad url",
      "File scheme,file:///etc/passwd,root,pw-4,unsafe scheme",
    ].join("\n");

    const parsed = parsePasswordCsv(csv, [existingLogin(["https://acme.com"], "dana@acme.com")]);
    expect(parsed.ready).toEqual([
      {
        site: "https://dashboard.stripe.com",
        origin: "https://dashboard.stripe.com",
        username: "dana@acme.com",
        password: "stripe-pw-1",
        totpSecret: "",
        nickname: "Stripe",
        hint: "Billing",
      },
    ]);
    expect(parsed.duplicates).toBe(2);
    expect(parsed.invalid).toBe(3);
  });

  it("marks all data rows invalid when required columns are absent", () => {
    const csv = "foo,bar\n1,2\n3,4";
    expect(parsePasswordCsv(csv, [])).toEqual({ ready: [], duplicates: 0, invalid: 2 });
  });
});
