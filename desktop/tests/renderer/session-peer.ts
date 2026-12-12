import type { RpcRequest, RpcSuccess, SessionEvent } from "../../src/contract/generated";
import { FakeSocket, type SocketPeer } from "./fake-socket";

export const SESSION = "acme";

export class Peer implements SocketPeer {
  refusing = false;
  answering = true;
  readonly sockets: FakeSocket[] = [];
  readonly requests: RpcRequest[] = [];
  readonly events: SessionEvent[] = [];
  keptAfter = 0;
  slowCatchUp = false;
  readonly catchUps: (() => void)[] = [];

  receive(socket: FakeSocket, request: RpcRequest): void {
    this.requests.push(request);
    if (!this.answering) return;
    const answer = (result: RpcSuccess["result"]) =>
      socket.deliver({ jsonrpc: "2.0", id: request.id, result });
    switch (request.method) {
      case "ping":
        return answer({});
      case "session.resume":
        return answer({ running: true, inflight: null, epoch: "e1", latest_seq: this.latest });
      case "session.events.since": {
        const { params } = request;
        const last_seen = "last_seen" in params ? params.last_seen : 0;
        const truncated = last_seen < this.keptAfter;
        const caughtUp = () =>
          answer({
            events: truncated ? [] : this.events.filter(({ seq }) => seq > last_seen),
            latest_seq: this.latest,
            truncated,
            epoch: "e1",
          });
        if (this.slowCatchUp) this.catchUps.push(caughtUp);
        else caughtUp();
        return;
      }
    }
  }

  forget(): void {}

  get latest(): number {
    return this.events.at(-1)?.seq ?? 0;
  }

  get socket(): FakeSocket | undefined {
    return this.sockets.at(-1);
  }

  says(delta: string): void {
    this.publish({
      type: "message.delta",
      session_id: SESSION,
      seq: this.latest + 1,
      payload: { text: delta },
    });
  }

  titles(title: string): void {
    this.publish({
      type: "session.title",
      session_id: SESSION,
      seq: this.latest + 1,
      payload: { title },
    });
  }

  private publish(event: SessionEvent): void {
    this.events.push(event);
    const socket = this.socket;
    if (socket?.readyState === FakeSocket.OPEN)
      socket.deliver({ jsonrpc: "2.0", method: "event", params: event });
  }

  calls(method: string): number {
    return this.requests.filter((request) => request.method === method).length;
  }
}
