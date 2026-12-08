// Connectors' LinkedIn box over the fake engine.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";
import { zipOf } from "./zip-of";

const NOW = new Date(2026, 9, 9, 9, 30);
const GOOGLE = connector({ id: "google", name: "Google", shelf: "mail_and_calendar" });
const NOTES =
  'Notes:\n"When exporting your connection data, you may notice that some of the email addresses are missing."\n\n';
const HEADER = "First Name,Last Name,URL,Email Address,Company,Position,Connected On";
const CONNECTIONS = `${NOTES}${HEADER}\nPriya,Shah,https://www.linkedin.com/in/priyashah,,Acme Inc,VP Operations,12 Mar 2024\n`;

async function openOtherWaysIn(engine: FakeEngine) {
  const page = await openMainWindow({ engine, sources: new FakeConnectors([GOOGLE]).sources });
  await railTo(page.user, /^Connectors/);
  const ways = await screen.findByRole("region", { name: "Other ways in" });
  return {
    ...page,
    ways,
    box: () => within(ways).getByLabelText("Drop your LinkedIn connections", { selector: "input" }),
  };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("Connectors: LinkedIn connections", () => {
  it("shows reading feedback only on the tile that took the file", async () => {
    const engine = new FakeEngine();
    engine.linkedIn.read = { connections: 1 };
    engine.rolodex.csvRead = { rows: 1 };
    const { user, ways, box } = await openOtherWaysIn(engine);
    const tiles = within(ways);
    const csv = "Drop a contacts CSV";
    const contacts = tiles.getByRole("button", { name: csv });
    const linkedIn = tiles.getByRole("button", { name: "Drop your LinkedIn connections" });

    await user.upload(box(), new File([CONNECTIONS], "Connections.csv", { type: "text/csv" }));
    await within(linkedIn).findByText("Last file: 9 Oct 2026 · 1 connection.");
    expect(contacts).toHaveTextContent("From any CRM export, with an email or name column.");
    expect(linkedIn).toHaveTextContent("Atlas is reading 1 connection into your Rolodex");

    await user.upload(
      tiles.getByLabelText(csv, { selector: "input" }),
      new File(["Email\ncontact@example.test\n"], "linkedin-leads.csv", { type: "text/csv" }),
    );
    await waitFor(() =>
      expect(contacts).toHaveTextContent("Atlas is reading 1 row into your Rolodex"),
    );
    expect(linkedIn).not.toHaveTextContent("Atlas is reading 1 row into your Rolodex");
    expect(linkedIn).toHaveTextContent("Last file: 9 Oct 2026 · 1 connection.");
  });

  it("LinkedIn's zip goes to Atlas as its Connections.csv and says who is in, leading to the Rolodex", async () => {
    const engine = new FakeEngine();
    engine.linkedIn.read = { connections: 1240 };
    const { user, ways, box } = await openOtherWaysIn(engine);
    expect(await within(ways).findByText(/No file yet\.$/)).toBeInTheDocument();
    const how = within(ways).getByText(/Settings, Data privacy, Get a copy of your data/);
    expect(how).not.toBeVisible();
    const key = within(ways).getByRole("button", { name: "How to get the file" });
    expect(key).toHaveAttribute("aria-expanded", "false");
    await user.click(key);
    expect(how).toBeVisible();

    const zip = await zipOf("Basic_LinkedInDataExport_10-09-2026.zip", {
      "Invitations.csv": "From,To,Sent At\n",
      "Connections.csv": CONNECTIONS,
    });
    await user.upload(box(), zip);

    const toRolodex = await screen.findByRole("button", {
      name: "Open the Rolodex: Your LinkedIn connections are handed in. Atlas is reading 1,240 connections into your Rolodex: they'll show on its pages once read, and a newer file shows who moved",
    });
    expect(engine.linkedIn.uploads).toEqual([
      { name: "Connections.csv", text: CONNECTIONS, continues: false },
    ]);
    expect(
      await within(ways).findByText(/Last file: 9 Oct 2026 · 1,240 connections\.$/),
    ).toBeInTheDocument();
    expect(within(ways).getByRole("list", { name: "Files you handed Atlas" })).toHaveTextContent(
      "Basic_LinkedInDataExport_10-09-2026.zip",
    );
    await user.click(toRolodex);
    expect(await screen.findByRole("heading", { level: 1, name: "Rolodex" })).toBeInTheDocument();
  });

  it("Connections.csv itself goes too, a large one in parts that each carry the header", async () => {
    const engine = new FakeEngine();
    const { user, box } = await openOtherWaysIn(engine);
    const rows = Array.from(
      { length: 2500 },
      (_, i) => `Person,${i},https://www.linkedin.com/in/p${i},,Acme Inc,Engineer,12 Mar 2024`,
    );
    const text = `${NOTES}${HEADER}\n${rows.join("\n")}\n`;

    await user.upload(box(), new File([text], "Connections.csv", { type: "text/csv" }));

    await screen.findByRole("button", {
      name: "Open the Rolodex: Your LinkedIn connections are handed in. Atlas is reading 2,500 connections into your Rolodex: they'll show on its pages once read, and a newer file shows who moved",
    });
    const parts = engine.linkedIn.uploads;
    expect(parts.map((p) => [p.name, p.continues])).toEqual([
      ["Connections.csv", false],
      ["Connections.csv", true],
      ["Connections.csv", true],
    ]);
    expect(parts.every((p) => p.text.startsWith(`${HEADER}\n`))).toBe(true);
    expect(parts.map((p) => p.text).join("")).toBe(
      [0, 1000, 2000].map((at) => `${HEADER}\n${rows.slice(at, at + 1000).join("\n")}\n`).join(""),
    );
    expect(engine.linkedIn.file.connections).toBe(2500);
  });

  it("a file that isn't LinkedIn's is refused in words, and a zip without Connections.csv never goes", async () => {
    const engine = new FakeEngine();
    engine.linkedIn.refusal =
      "It isn't LinkedIn's connections file. In the download LinkedIn sends you it's Connections.csv: drop the zip as it came, or that file.";
    const { user, box } = await openOtherWaysIn(engine);

    await user.upload(box(), new File(["Email,Name\n"], "hubspot.csv", { type: "text/csv" }));
    await waitFor(() =>
      expect(statuses()).toContain(`hubspot.csv: ${engine.linkedIn.refusal ?? ""}`),
    );

    await user.upload(
      box(),
      await zipOf("Complete_LinkedInDataExport.zip", { "Messages.csv": "FROM,TO\n" }),
    );
    await waitFor(() =>
      expect(statuses()).toContain(
        "Complete_LinkedInDataExport.zip: It has no Connections.csv in it. Ask LinkedIn for your data with Connections ticked and drop the zip it sends you.",
      ),
    );

    await userEvent
      .setup({ applyAccept: false })
      .upload(box(), new File(["not a zip"], "photo.zip", { type: "application/zip" }));
    await waitFor(() =>
      expect(statuses()).toContain(
        "photo.zip: Atlas couldn't open it as a zip. Drop the zip LinkedIn sent you as it came.",
      ),
    );
    expect(engine.linkedIn.uploads.map((u) => u.name)).toEqual(["hubspot.csv"]);
  });
});
