import { test } from "node:test";
import assert from "node:assert/strict";
import {
  segments,
  introduction,
  candidates,
  createFields,
  matches,
} from "../src/records/model";

test("touches open the exact Atlas record and source, ignoring unsafe or external paths", () => {
  const words =
    "Met [[people/sam|Sam]] at [[companies/acme.md]]. [Source](../raw/mail/2026.md#note)";
  const links = segments(words).filter((s) => s.path);
  assert.deepEqual(links, [
    { text: "Sam", path: "people/sam.md" },
    { text: "Acme", path: "companies/acme.md" },
    { text: "Source", path: "raw/mail/2026.md" },
  ]);
  for (const unsafe of [
    "https://example.org/raw/mail.md",
    "raw/../secret",
    "people/other/sam",
    "//raw/secret",
    "raw/%2E%2E/file",
  ]) {
    assert.ok(segments("[Link](" + unsafe + ")").every((s) => !s.path));
  }
});

test("requesting an introduction chooses a mutual contact without addressing the target", () => {
  const page = { path: "people/sam.md", name: "Sam" };
  const via = { path: "people/alex.md", name: "Alex" };
  const words = introduction(page, via);
  assert.match(words, /to Alex only/);
  assert.match(words, /people\/sam.md/);
  assert.match(words, /people\/alex.md/);
});

test("merge candidates can only be another record of the same kind", () => {
  const keep = { path: "people/sam.md", kind: "person" as const };
  const other = { path: "people/sam-a.md", kind: "person" as const };
  const company = { path: "companies/acme.md", kind: "company" as const };
  assert.deepEqual(candidates(keep, [keep, company, other]), [other]);
});

test("switching record type keeps personal handles out of a company request", () => {
  const data = {
    name: "  Acme ",
    contact: " acme.example, www.acme.example ",
    title: "Sales",
    company: "Parent",
    website: "",
    industry: "Finance",
    notes: " Notes ",
  };
  assert.deepEqual(createFields("company", data), {
    kind: "company",
    name: "Acme",
    domains: ["acme.example", "www.acme.example"],
    website: null,
    industry: "Finance",
    notes: "Notes",
    relationship: null,
  });
});

test("people already on screen remain findable by partial names without accents", () => {
  const person = {
    name: "Príya Shah",
    title: null,
    company_name: "Acme",
    emails: ["sam@example.org"],
    labels: [],
  };
  assert.ok(matches(person, "priy"));
  assert.ok(matches(person, "acm"));
  assert.ok(!matches(person, "ben"));
});
