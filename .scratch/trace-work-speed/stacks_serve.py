"""`atlas serve` with every thread's stack sampled every 10 ms into a JSON-lines file
(`{"at": <epoch>, "threads": {<name>: [<file:line function>, ...]}}`, innermost frame last), to
see what each thread was doing while the probe's answer waited. A diagnostic: sampling takes the
GIL too, so its runs' latencies aren't reported.

    uv run python .scratch/trace-work-speed/stacks_serve.py <stacks.jsonl> serve --port <port>"""

import json
import sys
import threading
import time
import traceback

from atlas.cli import main

log = open(sys.argv[1], "w", buffering=1)


def sample() -> None:
    names = {}
    while True:
        time.sleep(0.01)
        names.update({thread.ident: thread.name for thread in threading.enumerate()})
        threads = {}
        for ident, frame in sys._current_frames().items():
            if ident == threading.get_ident():
                continue
            stack = traceback.extract_stack(frame)[-12:]
            threads[names.get(ident, str(ident))] = [
                f"{entry.filename.split('/')[-1]}:{entry.lineno} {entry.name}" for entry in stack
            ]
        log.write(json.dumps({"at": time.time(), "threads": threads}) + "\n")


threading.Thread(target=sample, name="stack-sampler", daemon=True).start()
main(sys.argv[2:])
