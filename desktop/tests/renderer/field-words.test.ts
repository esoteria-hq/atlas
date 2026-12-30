// What an app's own names and values read as on a card, and what a raw request's key says.
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import {
  dayWords,
  fieldWords,
  pointsInside,
  scheduleWords,
  valueWords,
} from "../../src/renderer/lib/field-words";
import { yesKey } from "../../src/shared/yes-key";
import { PRICING_DRAFT } from "./fake-execution-reviews";

describe("a program's name for a field", () => {
  it.each([
    ["domain", "Company site"],
    ["full_name", "Name"],
    ["fullName", "Name"],
    ["companyDomain", "Company site"],
    ["linkedin_url", "LinkedIn"],
    ["due-date", "Due"],
    ["seniority_level", "Seniority level"],
    ["annualRevenueUSD", "Annual revenue usd"],
    ["crm_owner", "CRM owner"],
    ["HTMLBody", "Html body"],
    ["Company", "Company"],
  ])("%s reads %s", (name, words) => expect(fieldWords(name)).toBe(words));

  it.each([
    ["id", true],
    ["contact_id", true],
    ["sequenceId", true],
    ["Contact id", true],
    ["paid", false],
    ["bid", false],
    ["identity", false],
  ])("%s points inside the app: %s", (name, inside) => expect(pointsInside(name)).toBe(inside));
});

describe("a value written for a program", () => {
  const now = new Date(2026, 11, 25);
  it("says a day as every page does, with its year when it isn't this one's", () => {
    expect(dayWords("2026-10-11", now)).toBe("Oct 11");
    expect(dayWords("2027-01-04", now)).toBe("Jan 4, 2027");
    expect(dayWords("2026-02-30", now)).toBeNull();
    expect(dayWords("2026-10-11T09:00", now)).toBeNull();
  });

  it("leaves what it can't read as it is", () => {
    expect(valueWords("true")).toBe("Yes");
    expect(valueWords("Dinner with Acme on 2026-10-11")).toBe("Dinner with Acme on 2026-10-11");
  });
});

describe("when a campaign sends", () => {
  const NY = "America/New_York";
  it.each([
    [`Mon,Tue,Wed,Thu,Fri 09:00-17:00 ${NY}`, "Weekdays, 9 am to 5 pm"],
    ["Mon,Tue,Wed,Thu,Fri 09:00-17:00 Europe/Berlin", "Weekdays, 9 am to 5 pm Berlin time"],
    [`Mon,Tue,Wed,Thu 08:30-12:00 ${NY}`, "Mon to Thu, 8:30 am to 12 pm"],
    [`Mon,Wed 09:00-17:00 ${NY}`, "Mon, Wed, 9 am to 5 pm"],
    [`Mon,Tue,Wed,Thu,Fri,Sat,Sun 00:00-24:00 ${NY}`, "Every day, midnight to midnight"],
    ["Whenever it likes", "Whenever it likes"],
  ])("%s reads %s", (line, words) => expect(scheduleWords(line, NY)).toBe(words));

  it("says the day it starts", () =>
    expect(scheduleWords(`From ${new Date().getFullYear()}-10-11`)).toBe("From Oct 11"));
});

describe("a raw request's key", () => {
  const request = (heading: string, http_method: string, method_id: string): ApprovalCard => ({
    ...PRICING_DRAFT,
    kind: "microsoft.request",
    heading,
    yes_word: "Run",
    body: {
      kind: "microsoft.request",
      request: { app: "Microsoft", method_id, http_method, url: "https://x.example", body: "" },
    },
  });
  it.each([
    ["Share the numbers with Elena", "POST", "drive.items.invite", "Share"],
    ["Add a task: Call Priya", "POST", "tasks.tasks.insert", "Add"],
    ["Rename the folder", "PATCH", "drive.files.update", "Rename"],
    // The title says less than the request does: the request wins.
    ["Update the folder", "DELETE", "drive.files.delete", "Delete"],
    ["Share the numbers with Elena", "POST", "tasks.tasks.insert", "Run"],
    ["Follow up with Elena", "POST", "drive.items.invite", "Run"],
    ["Add what it finds", "GET", "drive.files.list", "Run"],
  ])("“%s” by %s %s is %s", (heading, method, id, key) =>
    expect(yesKey(request(heading, method, id))).toBe(key),
  );

  it("is the engine's own for every other card", () => {
    expect(yesKey({ ...PRICING_DRAFT, yes_word: "Send" })).toBe("Send");
  });
});
