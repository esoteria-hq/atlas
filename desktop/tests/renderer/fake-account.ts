// The fake engine's methods about the user's account and computers, as the engine answers them:
// who they are (rep.get, rep.rename), their export and forget, their clock, a file read from
// their Mac through the engine (mac_file.read) and a computer forgotten. What these read and
// change stays on the engine (`rep`, `memory`, `clocks`, `macFiles`, its stored sessions).
import { RPC_ERROR_CODES, type MailProvider } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";
import type { FakeStoredSessions } from "./fake-stored-sessions";

type AccountMethod =
  | "rep.get"
  | "rep.rename"
  | "rep.export"
  | "rep.forget"
  | "rep.clock"
  | "mac_file.read"
  | "rep.forget_device";

/** The account's methods over `engine`'s fields and its stored sessions. */
export function accountHandlers(
  engine: FakeEngine,
  stored: FakeStoredSessions,
): Pick<FakeEngine["handlers"], AccountMethod> {
  return {
    "rep.get": (_params, { answer }) => {
      // As the engine's: the mailbox is the first Google or Microsoft connection.
      const mail = engine.connections.find(
        (c): c is typeof c & { provider: MailProvider } =>
          c.provider === "google" || c.provider === "microsoft",
      );
      const mailbox = mail && { provider: mail.provider, address: mail.address };
      // As the engine's: every connection's address is the user's.
      const addresses = new Set([
        ...engine.rep.addresses,
        ...engine.connections.map((c) => c.address.toLowerCase()),
      ]);
      answer(
        structuredClone({
          ...engine.rep,
          mailbox: engine.rep.mailbox ?? mailbox ?? null,
          addresses: [...addresses].sort(),
        }),
      );
    },
    "rep.rename": ({ name }, { answer }) => {
      engine.rep.name = name.replace(/\s+/g, " ").trim();
      answer({ name: engine.rep.name });
    },
    "rep.export": (_params, { answer }) =>
      answer({
        exported_at: Date.now() / 1000,
        sessions: stored.listed().map((entry) => ({
          id: entry.id,
          kind: "chat",
          title: entry.title,
          last_activity_at: entry.last_activity_at,
          messages: (stored.get(entry.id)?.messages ?? []).map((message) => ({
            said_by: message.role === "rep" ? "you" : "atlas",
            text: message.text,
            at: message.created_at,
          })),
        })),
        memory: structuredClone(engine.memory),
        rolodex: [],
        glances: [],
      }),
    "rep.forget": (_params, { answer }) => {
      const sessions = stored.size;
      const { about_you, notes, your_voice } = engine.memory;
      stored.clear();
      engine.memory = { about_you: [], notes: [], your_voice: null };
      answer({
        sessions,
        memory: about_you.length + notes.length > 0 || your_voice !== null,
        kept_left_out: 0,
      });
    },
    "rep.clock": ({ timezone }, { answer }) => {
      engine.clocks.push(timezone);
      answer({ moved: true });
    },
    "mac_file.read": ({ path, offset }, { answer, refuse }) => {
      const data = engine.macFiles[path];
      if (!data) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "That file isn't on your Mac." });
        return;
      }
      const at = offset ?? 0;
      const chunk = data.subarray(at, at + 1_048_576);
      const slash = path.lastIndexOf("/");
      answer({
        name: path.slice(slash + 1),
        folder: path.slice(0, slash),
        size: data.length,
        data: btoa(String.fromCharCode(...chunk)),
        end: at + chunk.length >= data.length,
        fingerprint: "f".repeat(64),
        device_id: "mac-1",
        device_name: "Priya's MacBook",
      });
    },
    "rep.forget_device": ({ device_id }, { answer }) => {
      const before = engine.rep.devices.length;
      engine.rep.devices = engine.rep.devices.filter((device) => device.id !== device_id);
      answer({ forgotten: engine.rep.devices.length < before });
    },
  };
}
