"""Register the caller in a root-owned task cgroup before executing untrusted workload code."""

import json
import os
import socket
import sys

from cloud_computer.workload_control import SOCKET


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("A task group and executable are required")
    group, *arguments = sys.argv[1:]
    ready_fd = None
    if arguments[0] == "--registered-fd":
        ready_fd = int(arguments[1])
        arguments = arguments[2:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(10)
        peer.connect(str(SOCKET))
        peer.sendall(json.dumps({"operation": "register", "groups": [group]}).encode() + b"\n")
        with peer.makefile("rb") as stream:
            answer = json.loads(stream.readline(65_536))
        if answer.get("ok") is not True:
            raise SystemExit("The task workload could not be registered")
    if ready_fd is not None:
        os.write(ready_fd, b"1")
        os.close(ready_fd)
    os.execvpe(arguments[0], arguments, os.environ)


if __name__ == "__main__":
    main()
