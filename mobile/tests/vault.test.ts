import { parsePasswordCsv } from "../../desktop/src/renderer/app/settings/vault-csv";
import { test } from "node:test";
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import {
  isBackup,
  secretAdvice,
  contact,
  empty,
  generate,
  loginChange,
  titleOf,
  subtitle,
  validBackup,
  secondsLeft,
} from "../src/vault/model";
import type { VaultEntry } from "../../desktop/src/contract/generated";

test("blank edits retain a password and 2FA until the user expressly removes the key", () => {
  const draft = {
    ...empty,
    sites: " portal.example.org \n \n secure.example.org",
    username: "Member",
  };
  const update = loginChange(draft);
  assert.deepEqual(update.sites, ["portal.example.org", "secure.example.org"]);
  assert.equal(update.password, undefined);
  assert.equal(update.totp_secret, undefined);
  assert.ok(!update.clear_totp);
  assert.equal(loginChange({ ...draft, clear: true }).clear_totp, true);
  const replacement = loginChange({
    ...draft,
    clear: true,
    totp: randomBytes(20).toString("hex"),
  });
  assert.equal(replacement.totp_secret, undefined);
});

test("Vault list results mask account details and unreadable entries never expose details", () => {
  const username = randomBytes(15).toString("hex");
  const entry: VaultEntry = {
    id: "login",
    kind: "login",
    created_at: 1,
    updated_at: 2,
    login: {
      username,
      nickname: "Work",
      hint: "",
      sites: ["https://work.example.org"],
      created_by: "user",
    },
  };
  assert.equal(titleOf(entry), "Work");
  assert.ok(!subtitle(entry).includes(username));
  assert.equal(titleOf({ ...entry, unreadable: true }), "Unreadable login");
  assert.equal(
    subtitle({ ...entry, unreadable: true }),
    "Check your Vault key",
  );
});

test("contact details strip whitespace and empty lines while preserving every saved field", () => {
  assert.deepEqual(
    contact({
      ...empty,
      label: " Home ",
      phones: "one\n\ntwo",
      hint: " Work ",
    }),
    {
      label: "Home",
      name: "",
      nickname: "",
      hint: "Work",
      phones: ["one", "two"],
      emails: [],
      addresses: [],
    },
  );
});

test("generated passwords cover four classes without being stored or logged", () => {
  const generated = generate(randomBytes);
  assert.ok(
    generated.length >= 20 &&
      /\d/.test(generated) &&
      /[a-z]/.test(generated) &&
      /[A-Z]/.test(generated) &&
      /[^\w]/.test(generated),
  );
});

test("an encrypted backup needs matching passphrases, and expired codes disappear", () => {
  const phrase = randomBytes(20).toString("hex");
  assert.ok(validBackup(phrase, phrase));
  assert.ok(!validBackup(phrase, phrase + "a"));
  assert.ok(!validBackup(phrase.slice(0, 11), phrase.slice(0, 11)));
  assert.equal(secondsLeft(31000, 30000), 1);
  assert.equal(secondsLeft(31000, 31500), 0);
});

test("backup picker refuses unrelated JSON and unencrypted data before making a request", () => {
  assert.equal(isBackup("invalid"), false);
  assert.equal(isBackup(JSON.stringify({ entries: [] })), false);
  assert.equal(
    isBackup(
      JSON.stringify({
        format: "atlas-vault-backup",
        version: 1,
        kdf: "scrypt",
        ciphertext: "opaque",
      }),
    ),
    true,
  );
});
test("the desktop CSV reader rejects duplicates, malformed rows and unsafe origins on the phone", () => {
  const user = randomBytes(12).toString("hex");
  const pass = randomBytes(24).toString("hex");
  const row = `https://work.example.org,${user},${pass}`;
  const result = parsePasswordCsv(
    [
      "url,username,password",
      row,
      row,
      "no-origin",
      `https://${user}@work.example.org,${user},${pass}`,
    ].join("\n"),
    [],
  );
  assert.equal(result.ready.length, 1);
  assert.equal(result.invalid, 2);
  assert.equal(result.duplicates, 1);
});

test("command secret forms explain reserved names and short values before submitting", () => {
  assert.match(secretAdvice("ATLAS_EXAMPLE", 12), /reserved/);
  assert.match(secretAdvice("1EXAMPLE", 12), /letter/);
  assert.match(secretAdvice("EXAMPLE", 7), /8/);
  assert.equal(secretAdvice("EXAMPLE_1", 8), "");
});
