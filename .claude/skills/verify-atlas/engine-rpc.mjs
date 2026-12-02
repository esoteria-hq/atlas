// One JSON-RPC call on a run's engine, as the desktop makes it: on /ws, with the bearer
// subprotocol; the engine's notifications on the way are skipped.

/** `method` with `params` on the engine at `port`, signed in with `key`; its result, or an error
 * naming the method when it refuses, errs or doesn't answer within `timeoutMs`. */
export function engineCall({ port, key, method, params, timeoutMs = 30_000 }) {
  return new Promise((done, failed) => {
    const socket = new WebSocket(`ws://127.0.0.1:${port}/ws`, [`atlas-bearer.${key}`]);
    const timer = setTimeout(() => {
      socket.close();
      failed(new Error(`${method}: no answer in ${timeoutMs / 1000}s`));
    }, timeoutMs);
    socket.onopen = () => socket.send(JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }));
    socket.onerror = () => {
      clearTimeout(timer);
      socket.close();
      failed(new Error(`${method}: the engine's /ws refused the connection`));
    };
    socket.onmessage = (event) => {
      const message = JSON.parse(String(event.data));
      if (message.id !== 1) return;
      clearTimeout(timer);
      socket.close();
      if (message.error) failed(new Error(`${method}: ${JSON.stringify(message.error)}`));
      else done(message.result);
    };
  });
}
