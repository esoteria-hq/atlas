// Sending the user's message so it runs once, asking after a lost answer whether it landed.
import type { PromptSubmitParams } from "../../contract/generated";
import { type EngineClient, EngineError, NeverReceived } from "../api";

/** The message hasn't reached Atlas, so the user can send it again: under the same id when it
 * goes through `engine.command`, since the first may still arrive. */
export class NotSent extends NeverReceived {
  constructor() {
    super("The message didn't reach Atlas.");
    this.name = "NotSent";
  }
}

/** Atlas couldn't say whether the message landed (asking failed with `cause`): its fate is
 * unknown, so it is neither refused nor not sent. */
export class Unconfirmed extends Error {
  constructor(readonly cause: unknown) {
    super("Atlas couldn't say whether it received the message.");
    this.name = "Unconfirmed";
  }
}

interface SendOnce {
  /** False once the user has left what the message was sent in: asking whether it landed stops. */
  current: () => boolean;
  /** The answer didn't come, for want of a connection (`error`): whether the message landed is
   * being asked. */
  unsure?: (error: EngineError) => void;
  /** The submit may wait for the run going (a correction). */
  waitForRun?: boolean;
  /** The message's id: the request key of the intent it is a step of (`engine.command`); a new
   * one when left out. */
  id?: string;
}

/**
 * Submit the user's message and resolve with the id the engine stored it under. When the
 * connection fails before the answer, the answer is the one `prompt.status` gives once connected
 * again: the stored id, a `NotSent` rejection, or `Unconfirmed` when the engine fails to say.
 * Rejects with the engine's refusal of the message as it came, and with the connection's failure
 * when `current` stops holding before the engine said.
 */
export async function submitOnce(
  engine: EngineClient,
  params: Omit<PromptSubmitParams, "client_message_id">,
  { current, unsure, waitForRun = false, id = crypto.randomUUID() }: SendOnce,
): Promise<number> {
  const sent = { ...params, client_message_id: id };
  try {
    return (await engine.request("prompt.submit", sent, { waitForRun })).message_id;
  } catch (error) {
    if (!isConnectionFailure(error)) throw error;
    unsure?.(error);
    return landed(engine, sent.session_id, sent.client_message_id, () => {
      if (!current()) throw error;
    });
  }
}

async function landed(
  engine: EngineClient,
  sessionId: string,
  clientId: string,
  stillAsking: () => void,
): Promise<number> {
  let open = engine.state === "open" ? null : nextOpen(engine);
  for (;;) {
    if (open) await open.opened;
    stillAsking();
    open = nextOpen(engine);
    try {
      const status = await engine.request(
        "prompt.status",
        { session_id: sessionId, client_message_id: clientId },
        { waitForRun: true },
      );
      open.stop();
      if (!status.received || status.message_id === null) throw new NotSent();
      return status.message_id;
    } catch (error) {
      if (error instanceof NotSent) throw error;
      if (!isConnectionFailure(error)) {
        open.stop();
        throw new Unconfirmed(error);
      }
    }
  }
}

const isConnectionFailure = (error: unknown): error is EngineError =>
  error instanceof EngineError && error.code === null;

function nextOpen(engine: EngineClient) {
  let stop = () => {};
  const opened = new Promise<void>((resolve) => {
    stop = engine.onState((state) => {
      if (state !== "open") return;
      stop();
      resolve();
    });
  });
  return { opened, stop };
}
