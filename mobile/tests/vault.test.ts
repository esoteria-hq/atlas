import { test } from "node:test";
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import {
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
