// Audio survives a failed registration/upload and is deleted only after a durable engine receipt.
import { mkdtemp, readFile, readdir, rm, utimes, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { expect, it, vi } from "vitest";
import { version } from "../../package.json";
import { MeetingOutbox } from "../../src/main/meetings/outbox";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { EngineError } from "../../src/shared/engine-client";

it("retains audio while offline and replays exactly the same registered metadata", async () => {
  const directory = await mkdtemp(join(tmpdir(), "atlas-meeting-"));
  const request = vi.fn().mockRejectedValue(new Error("offline"));
  const fetch = vi
    .fn()
    .mockResolvedValue(new Response(JSON.stringify({ stored: true, recording_id: "take" })));
  vi.stubGlobal("fetch", fetch);
  const speakers = vi.fn(async () => [{ start: 0, end: 2, speaker: 0 }]);
  const box = new MeetingOutbox(
    directory,
    request,
    () => ({ serverUrl: "https://atlas.example", token: "fake" }),
    speakers,
    () => undefined,
  );
  const live = {
    recording_id: "take",
    meeting_id: null,
    title: "Call",
    started_at: "2026-10-10T09:00:00Z",
  };
  try {
    await box.begin(live);
    await writeFile(box.audio("take"), "audio");
    await box.finish(live, "2026-10-10T10:00:00Z");
    await box.replay();
    expect(await readdir(directory)).toEqual(expect.arrayContaining(["take.m4a", "take.json"]));
    const first = structuredClone(request.mock.calls[0]?.[1]);
    request.mockResolvedValue({ recording: {} } as never);
    await box.replay();
    expect(request.mock.calls.at(-1)?.[1]).toEqual(first);
    expect(speakers).toHaveBeenCalledTimes(1);
    expect(await readdir(directory)).toEqual([]);
    expect(fetch.mock.calls[0]?.[1].headers.Authorization).toBe("Bearer fake");
    expect(fetch.mock.calls[0]?.[1].headers["x-atlas-client-version"]).toBe(version);
  } finally {
    vi.unstubAllGlobals();
    await rm(directory, { recursive: true, force: true });
  }
});

it("retries a recent interrupted take without recovering the current recorder", async () => {
  const directory = await mkdtemp(join(tmpdir(), "atlas-meeting-restart-"));
  const makeBox = () =>
    new MeetingOutbox(
      directory,
      vi.fn().mockRejectedValue(new Error("offline")),
      () => ({ serverUrl: "https://atlas.example", token: "fake" }),
      async () => [],
      () => undefined,
    );
  const former = makeBox();
  const live = {
    recording_id: "take",
    meeting_id: null,
    title: "Call",
    started_at: new Date(Date.now() - 60_000).toISOString(),
  };
  try {
    await former.begin(live);
    await writeFile(former.audio("take"), "audio");
    const restarted = makeBox();
    await restarted.recover();
    expect(await readdir(directory)).toContain("take.live.json");
    const old = new Date(Date.now() - 31_000);
    await utimes(former.audio("take"), old, old);
    await former.recover();
    expect(await readdir(directory)).toContain("take.live.json");
    await restarted.recover();
    await restarted.replay();
    expect(await readdir(directory)).toContain("take.json");
    expect(await readdir(directory)).not.toContain("take.live.json");
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

it("keeps a take with its original profile when the desktop signs into another rep", async () => {
  const directory = await mkdtemp(join(tmpdir(), "atlas-meeting-owner-"));
  const request = vi.fn().mockRejectedValue(new Error("offline"));
  let token = "original-rep";
  const box = new MeetingOutbox(
    directory,
    request,
    () => ({ serverUrl: "https://atlas.example", token }),
    async () => [],
    () => undefined,
  );
  const live = {
    recording_id: "take",
    meeting_id: null,
    title: "Call",
    started_at: new Date(Date.now() - 60_000).toISOString(),
  };
  try {
    await box.begin(live);
    await writeFile(box.audio("take"), "audio");
    await box.finish(live, new Date(Date.now() + 1000).toISOString());
    await box.replay();
    request.mockClear();
    token = "another-rep";
    await box.replay();
    expect(request).not.toHaveBeenCalled();
    expect(await readdir(directory)).toContain("take.m4a");
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

it("keeps a take whose saved metadata an older app wrote in another shape, and doesn't send it", async () => {
  const directory = await mkdtemp(join(tmpdir(), "atlas-meeting-shape-"));
  const request = vi.fn().mockRejectedValue(new Error("offline"));
  const changed = vi.fn();
  const box = new MeetingOutbox(
    directory,
    request,
    () => ({ serverUrl: "https://atlas.example", token: "fake" }),
    async () => [],
    changed,
  );
  const live = {
    recording_id: "take",
    meeting_id: null,
    title: "Call",
    started_at: "2026-10-10T09:00:00Z",
  };
  try {
    await box.begin(live);
    await writeFile(box.audio("take"), "audio");
    await box.finish(live, "2026-10-10T10:00:00Z");
    await box.replay();
    const saved = await readFile(join(directory, "take.json"), "utf8");
    await writeFile(join(directory, "take.json"), saved.replace(/}$/, ',"speakers":"far end"}'));
    request.mockReset();
    request.mockResolvedValue({ recording: {} });
    await box.replay();
    expect(request).not.toHaveBeenCalled();
    expect(await readdir(directory)).toEqual(expect.arrayContaining(["take.m4a", "take.json"]));
    expect(changed).toHaveBeenLastCalledWith(1, expect.stringContaining("couldn't be read"));
    await writeFile(join(directory, "take.json"), "{not json");
    await box.replay();
    expect(request).not.toHaveBeenCalled();
    expect(await readdir(directory)).toEqual(expect.arrayContaining(["take.m4a", "take.json"]));
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

it("leaves an interrupted take alone when its saved details are in another shape", async () => {
  const directory = await mkdtemp(join(tmpdir(), "atlas-meeting-live-shape-"));
  const changed = vi.fn();
  const box = new MeetingOutbox(
    directory,
    vi.fn().mockRejectedValue(new Error("offline")),
    () => ({ serverUrl: "https://atlas.example", token: "fake" }),
    async () => [],
    changed,
  );
  try {
    await writeFile(box.audio("take"), "audio");
    const old = new Date(Date.now() - 60_000);
    await utimes(box.audio("take"), old, old);
    await writeFile(
      join(directory, "take.live.json"),
      JSON.stringify({
        recording_id: "take",
        meeting_id: null,
        title: "Call",
        started_at: old.toISOString(),
        ended_at: 1_760_000_000,
      }),
    );
    await box.recover();
    expect(await readdir(directory)).toContain("take.live.json");
    expect(await readdir(directory)).not.toContain("take.json");
    expect(changed).toHaveBeenLastCalledWith(1, expect.stringContaining("couldn't be recovered"));
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

async function saved(ids: string[]) {
  const directory = await mkdtemp(join(tmpdir(), "atlas-meeting-line-"));
  const register = vi.fn<(server: unknown, params: { recording_id: string }) => Promise<unknown>>(
    async () => {
      throw new Error("offline");
    },
  );
  const upload = vi.fn(async (url: string) => {
    const id = /recordings\/([^/]+)\/audio/.exec(url)?.[1];
    return new Response(JSON.stringify({ stored: true, recording_id: id }));
  });
  vi.stubGlobal("fetch", upload);
  const changed = vi.fn<(pending: number, problem: string | null) => void>();
  const signIn = { token: "this-user" };
  const outbox = () =>
    new MeetingOutbox(
      directory,
      register,
      () => ({ serverUrl: "https://atlas.example", token: signIn.token }),
      async () => [],
      changed,
    );
  const box = outbox();
  const record = async (id: string) => {
    const live = {
      recording_id: id,
      meeting_id: null,
      title: id,
      started_at: "2026-10-10T09:00:00Z",
    };
    await box.begin(live);
    await writeFile(box.audio(id), "audio");
    await box.finish(live, "2026-10-10T10:00:00Z");
  };
  for (const id of ids) await record(id);
  await box.replay();
  register.mockReset().mockImplementation(async () => ({ recording: {} }));
  const sent = () => register.mock.calls.map(([, params]) => params.recording_id);
  const done = async () => {
    vi.unstubAllGlobals();
    await rm(directory, { recursive: true, force: true });
  };
  return { directory, box, outbox, record, register, upload, changed, signIn, sent, done };
}
const refusal = (status: number) => async () => new Response("no", { status });

it("keeps a recording whose saved details can't be read, and still uploads the ones after it", async () => {
  const line = await saved(["first", "second"]);
  try {
    await writeFile(join(line.directory, "first.json"), "{not json");
    await line.box.replay();
    expect(line.sent()).toEqual(["second"]);
    expect((await readdir(line.directory)).sort()).toEqual(["first.json", "first.m4a"]);
    expect(line.changed).toHaveBeenLastCalledWith(
      1,
      "One recording couldn't be read, so Atlas kept it on this computer without uploading it.",
    );
  } finally {
    await line.done();
  }
});

it("keeps another sign-in's recording while this sign-in's recordings upload", async () => {
  const line = await saved(["first"]);
  try {
    line.signIn.token = "another-user";
    await line.record("second");
    await line.box.replay();
    expect(line.sent()).toEqual(["second"]);
    expect((await readdir(line.directory)).sort()).toEqual(["first.json", "first.m4a"]);
    expect(line.changed).toHaveBeenLastCalledWith(
      1,
      "One recording made under another Atlas sign-in is kept on this computer and isn't uploaded to this one.",
    );
  } finally {
    await line.done();
  }
});

it("keeps the details of a recording whose audio is gone, without registering it, and uploads the rest", async () => {
  const line = await saved(["first", "second"]);
  try {
    await rm(line.box.audio("first"));
    await line.box.replay();
    expect(line.sent()).toEqual(["second"]);
    expect(await readdir(line.directory)).toEqual(["first.json"]);
    expect(line.changed).toHaveBeenLastCalledWith(
      1,
      "One recording has no audio left on this computer, so it can't be uploaded.",
    );
  } finally {
    await line.done();
  }
});

it("keeps recordings the server refuses, doesn't resend them until Atlas starts again, and uploads the rest", async () => {
  const line = await saved(["first", "second", "third"]);
  try {
    line.register.mockImplementation(async (_server, params) => {
      if (params.recording_id === "first")
        throw new EngineError(RPC_ERROR_CODES.INVALID_PARAMS, "Not a recording.");
      return { recording: {} };
    });
    line.upload.mockImplementation(async (url: string) =>
      url.includes("second")
        ? new Response("too large", { status: 413 })
        : new Response(JSON.stringify({ stored: true, recording_id: "third" })),
    );
    await line.box.replay();
    expect(line.sent()).toEqual(["first", "second", "third"]);
    expect((await readdir(line.directory)).sort()).toEqual([
      "first.json",
      "first.m4a",
      "second.json",
      "second.m4a",
    ]);
    const refused =
      "The server didn't accept 2 recordings, so Atlas kept them on this computer without uploading them.";
    expect(line.changed).toHaveBeenLastCalledWith(2, refused);
    line.register.mockClear();
    line.upload.mockClear();
    await line.box.replay();
    expect(line.sent()).toEqual([]);
    expect(line.upload).not.toHaveBeenCalled();
    expect(line.changed).toHaveBeenLastCalledWith(2, refused);
    await line.outbox().replay();
    expect(line.sent()).toEqual(["first", "second"]);
  } finally {
    await line.done();
  }
});

it("stops at the first recording while the server can't take any, and keeps every recording", async () => {
  const line = await saved(["first", "second"]);
  const stops = async () => {
    line.register.mockClear();
    await line.box.replay();
    expect(line.sent()).toEqual(["first"]);
  };
  try {
    line.register.mockRejectedValue(new EngineError(null, "Atlas isn't connected."));
    await stops();
    line.register.mockRejectedValue(
      new EngineError(RPC_ERROR_CODES.INTERNAL_ERROR, "Internal error."),
    );
    await stops();
    line.register.mockImplementation(async () => ({ recording: {} }));
    for (const status of [409, 429, 500, 502, 503]) {
      line.upload.mockImplementation(refusal(status));
      await stops();
    }
    line.upload.mockRejectedValue(new TypeError("fetch failed"));
    await stops();
    expect(await readdir(line.directory)).toHaveLength(4);
    expect(line.changed).toHaveBeenLastCalledWith(
      2,
      "The recording is saved on this computer. Atlas will upload it when the server is reachable.",
    );
  } finally {
    await line.done();
  }
});

it("stops and says so when Atlas's sign-in or plan is what the server refuses", async () => {
  const line = await saved(["first", "second"]);
  try {
    line.upload.mockImplementation(refusal(401));
    await line.box.replay();
    expect(line.sent()).toEqual(["first"]);
    expect(line.changed).toHaveBeenLastCalledWith(
      2,
      "The recording is saved on this computer. Atlas will upload it once you sign in again.",
    );
    line.upload.mockImplementation(refusal(402));
    line.register.mockClear();
    await line.box.replay();
    expect(line.sent()).toEqual(["first"]);
    expect(line.changed).toHaveBeenLastCalledWith(
      2,
      "The recording is saved on this computer. Atlas will upload it once your Atlas plan is active again.",
    );
  } finally {
    await line.done();
  }
});

it("before the key ends, sends a take finished while another send was under way, and every recording waiting", async () => {
  const line = await saved(["first"]);
  try {
    let letGo: () => void = () => undefined;
    line.register.mockImplementationOnce(
      () => new Promise((resolve) => (letGo = () => resolve({ recording: {} }))),
    );
    const underWay = line.box.replay();
    await vi.waitFor(() => expect(line.sent()).toEqual(["first"]));
    await line.record("stopped at sign-out");
    letGo();

    await line.box.sendNow(60_000);

    expect(line.sent()).toEqual(["first", "stopped at sign-out"]);
    expect(await readdir(line.directory)).toEqual([]);
    await underWay;
  } finally {
    await line.done();
  }
});

it("before the key ends, gives up on a send that runs past the wait, so Sign out goes on", async () => {
  const line = await saved(["slow"]);
  try {
    line.upload.mockImplementation(
      (_url: string, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) =>
          init?.signal?.addEventListener("abort", () => reject(new Error("aborted"))),
        ),
    );

    await line.box.sendNow(50);
    await line.box.forget();

    expect(line.sent()).toEqual(["slow"]);
    expect(await readdir(line.directory).catch(() => [])).toEqual([]);
  } finally {
    await line.done();
  }
});

it("Sign out deletes every recording waiting to be sent, and says none wait", async () => {
  const directory = await mkdtemp(join(tmpdir(), "atlas-meeting-sign-out-"));
  const changed = vi.fn();
  const box = new MeetingOutbox(
    directory,
    vi.fn().mockRejectedValue(new Error("offline")),
    () => ({ serverUrl: "https://atlas.example", token: "fake" }),
    async () => [],
    changed,
  );
  const live = {
    recording_id: "take",
    meeting_id: null,
    title: "Pricing call with Dana",
    started_at: "2026-10-10T09:00:00Z",
  };
  try {
    await box.begin(live);
    await writeFile(box.audio("take"), "audio");
    await box.finish(live, "2026-10-10T10:00:00Z");
    await box.replay();
    expect(await readdir(directory)).toEqual(expect.arrayContaining(["take.m4a", "take.json"]));

    await box.forget();

    expect(await readdir(directory).catch(() => [])).toEqual([]);
    expect(changed).toHaveBeenLastCalledWith(0, null);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
