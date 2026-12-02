// The engine saying a chat's turn state (`turn.state`), as an engine that sends turn states does;
// a test that never says one drives an engine from before turn states.
import type { ProfileEventFrame, Turn, TurnStatePayload } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

/** The engine says the chat's turn is `turn`, fresh for `freshFor` seconds, on every open socket
 * (the desktop keeps each chat's by its session id). */
export function sayTurn(engine: FakeEngine, sessionId: string, turn: Turn, freshFor = 90): void {
  const payload: TurnStatePayload = {
    session_id: sessionId,
    turn_id: `turn-of-${sessionId}`,
    turn,
    built_at: Date.now() / 1000,
    fresh_for: freshFor,
  };
  const frame: ProfileEventFrame = {
    jsonrpc: "2.0",
    method: "event",
    params: { type: "turn.state", payload },
  };
  for (const socket of engine.sockets) socket.deliver(frame);
}
