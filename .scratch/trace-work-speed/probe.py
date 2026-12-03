"""The probe: on one /ws connection, as the desktop keeps one, ask `session.list` (the rail's chat
list, which the app reads on every chat change) every 15 ms and write each answer's latency.

    uv run python .scratch/trace-work-speed/probe.py <port> <token> <out.csv>

Runs until killed (SIGTERM); each line is `sent_at_epoch,latency_ms,ok`."""

import asyncio
import json
import signal
import sys
import time

from websockets.asyncio.client import connect


async def main(port: int, token: str, out: str) -> None:
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    with open(out, "w", buffering=1) as file:
        file.write("sent_at,latency_ms,ok\n")
        async with connect(
            f"ws://127.0.0.1:{port}/ws",
            subprotocols=[f"atlas-bearer.{token}"],  # type: ignore[list-item]
            max_size=None,
        ) as socket:
            ask = 0
            while not stop.is_set():
                ask += 1
                sent_at, started = time.time(), time.perf_counter()
                await socket.send(
                    json.dumps(
                        {"jsonrpc": "2.0", "id": ask, "method": "session.list", "params": {}}
                    )
                )
                while True:
                    message = json.loads(await socket.recv())
                    if message.get("id") == ask:
                        break
                latency = (time.perf_counter() - started) * 1000
                ok = "result" in message
                file.write(f"{sent_at:.4f},{latency:.2f},{int(ok)}\n")
                await asyncio.sleep(0.015)


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]), sys.argv[2], sys.argv[3]))
