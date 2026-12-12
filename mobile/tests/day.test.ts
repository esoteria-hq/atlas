import { test } from "node:test";
import assert from "node:assert/strict";
import {
  dayKey,
  monthLabel,
  onDay,
  wallTime,
  windowFor,
  available,
  invitation,
  parseGuests,
} from "../src/day/time.ts";

test("narrow calendars abbreviate the month and keep the year", () => {
  const d = new Date(2026, 11, 12);
  const local = (month: "short" | "long") =>
    new Intl.DateTimeFormat(undefined, { month, year: "numeric" }).format(d);
  assert.equal(monthLabel(d, 320), local("short"));
  assert.equal(monthLabel(d, 375), local("long"));
});

test("the day is local, with all-day end dates exclusive and an overnight event shown twice", () => {
  const d = new Date(2026, 11, 31, 18);
  assert.equal(dayKey(d), "2026-12-31");
  const { start, end } = windowFor(d, 1);
  assert.equal(new Date(start).getHours(), 0);
  assert.equal(dayKey(new Date(end)), "2027-01-01");
  const holiday = {
    start: "2026-12-31T00:00:00+14:00",
    end: "2027-01-01T00:00:00+14:00",
    all_day: true,
  };
  assert.ok(onDay(holiday, d));
  assert.ok(!onDay(holiday, new Date(end)));
  const late = {
    start: d.toISOString(),
    end: new Date(2027, 0, 1, 1).toISOString(),
  };
  assert.ok(onDay(late, d) && onDay(late, new Date(end)));
  assert.equal(wallTime("2026-02-29", "15:30"), null);
  assert.equal(wallTime("2026-02-28", "24:01"), null);
  assert.equal(wallTime("2026-12-31", "18:00")?.getTime(), d.getTime());
});

test("invisible guest calendars are disclosed and only known open times can be suggested", () => {
  const day = new Date(2026, 11, 14);
  const guests = parseGuests(
    " Alice@example.com, bob@example.com; ALICE@example.com",
  );
  assert.deepEqual(guests, ["alice@example.com", "bob@example.com"]);
  const busy = {
    start: new Date(2026, 11, 14, 9).toISOString(),
    end: new Date(2026, 11, 14, 10).toISOString(),
  };
  const data = { mine: [], guests: { [guests[0]]: [busy] } };
  const { blocks, unknown } = available(day, 30, guests, data, day.getTime());
  assert.deepEqual(unknown, ["bob@example.com"]);
  assert.equal(blocks[0].start, busy.end);
  assert.ok(
    !available(day, 30, guests, { ...data, mine: null }, day.getTime()).blocks
      .length,
  );
  assert.ok(
    !available(day, 30, guests, { ...data, incomplete: true }, day.getTime())
      .blocks.length,
  );
});

test("one time creates an invite and valid alternatives prepare an offer", () => {
  const block = { start: "2027-01-08T10:00:00Z", end: "2027-01-08T10:30:00Z" };
  const later = { start: "2027-01-09T10:00:00Z", end: "2027-01-09T10:30:00Z" };
  const draft = {
    guests: ["a@example.com"],
    title: " Sync ",
    agenda: "",
    location: "",
    conference: true,
    account: "work",
    minutes: 30,
  };
  assert.equal(invitation(draft, []), null);
  const a = invitation(draft, [block]);
  assert.equal(a?.kind, "invite");
  assert.ok(
    a?.kind === "invite" &&
      a.params.title === "Sync" &&
      a.params.connection_id === "work",
  );
  const b = invitation(draft, [later, block]);
  assert.equal(b?.kind, "offer");
  assert.ok(b?.kind === "offer" && b.params.blocks[0] === block);
  assert.equal(invitation({ ...draft, guests: [] }, [block, later]), null);
  assert.equal(invitation({ ...draft, guests: ["who?"] }, [block]), null);
  assert.equal(invitation(draft, [block, block]), null);
});

test("the transcript uses elapsed time and filtering keeps speaker names searchable", async () => {
  const { elapsed, findTurns } = await import("../src/day/transcript.ts");
  const turns = [
    { at_sec: 3602.1, speaker: "Claire", text: "Follow up tomorrow." },
    { at_sec: 3800, speaker: "Speaker 2", text: "I will." },
  ];
  assert.equal(elapsed(3602.1), "1:00:02");
  assert.deepEqual(findTurns(turns, " claire "), turns.slice(0, 1));
  assert.deepEqual(findTurns(turns, "I WILL"), turns.slice(1));
});

test("failed recorder uploads keep their identity and stop without following redirects", async () => {
  const { upload } = await import("../src/day/upload.ts");
  const profile = { serverUrl: "https://mini.example/atlas", token: "test" };
  const take = {
    recording_id: "2e2f691b-eab3-4f00-9a4b-ecf49bf532a7",
    started_at: "2026-01-01T10:00:00Z",
    ended_at: "2026-01-01T10:02:00Z",
    sha256: "0".repeat(64),
    title: "Test",
  };
  const calls: string[] = [];
  const register = async (input: typeof take) => {
    calls.push(input.recording_id);
    return "meeting";
  };
  const bytes = new Uint8Array([0]);
  await assert.rejects(
    upload(
      profile,
      take,
      bytes,
      register,
      async () => new Response(null, { status: 503 }),
    ),
  );
  assert.equal(
    await upload(profile, take, bytes, register, async (url, init) => {
      assert.equal(
        url,
        profile.serverUrl + "/recordings/" + take.recording_id + "/audio",
      );
      assert.equal(init?.redirect, "error");
      assert.equal(init?.method, "PUT");
      assert.equal(
        new Headers(init?.headers).get("authorization"),
        "Bearer test",
      );
      return Response.json({ recording_id: take.recording_id, stored: true });
    }),
    "meeting",
  );
  assert.deepEqual(calls, [take.recording_id, take.recording_id]);
});
