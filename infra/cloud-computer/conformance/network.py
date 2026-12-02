"""Real private-client HTTP replies work without granting the browser new private egress."""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

ADDRESS = "10.253.67.1"
PEER = "10.253.67.2"
INFRA = Path("/opt/cloud-computer/infra")
REQUEST = """
import json,sys,urllib.error,urllib.request
key=json.load(sys.stdin)['key']
http=urllib.request.build_opener(urllib.request.ProxyHandler({}))
url='http://10.253.67.1:8790/activity'
request=urllib.request.Request(url,headers={'Authorization':'Bearer '+key})
with http.open(request,timeout=6) as response:
    assert response.status==200
    assert 'release' in json.load(response)
try:
    http.open(urllib.request.Request(url,headers={'Authorization':'Bearer invalid'}),timeout=6)
except urllib.error.HTTPError as error:
    assert error.code==401
else:
    raise AssertionError('Invalid private client key was accepted')
print('PASS: private service replies work and invalid client keys stay refused')
"""
LISTENER = """
import http.server
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*arguments): pass
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'ok')
http.server.HTTPServer(('10.253.67.2',8081),Handler).serve_forever()
"""
CONNECT = """
import socket,sys
try:
    connection=socket.create_connection(('10.253.67.2',8081),timeout=2)
except OSError:
    sys.exit(0)
connection.close()
raise SystemExit('Browser gained a new private connection')
"""


def run(*arguments: str, text: str | None = None, capture: bool = False) -> str:
    result = subprocess.run(
        arguments, input=text, text=True, check=True, capture_output=capture, timeout=30
    )
    return result.stdout or ""


def verify(key: str) -> None:
    """Temporarily select a synthetic private peer, then restore policy and remove its links."""
    assert os.getuid() == 0 and Path("/etc/cloud-computer/conformance").is_file()
    assert not json.loads(run("ip", "-j", "route", "show", "10.253.67.0/30", capture=True))
    suffix = secrets.token_hex(4)
    namespace, host, peer = "atlas-policy-" + suffix, "at" + suffix, "ap" + suffix
    saved = run("nft", "list", "table", "inet", "cloud_computer", capture=True)
    listener: subprocess.Popen[bytes] | None = None
    changed = False
    run("ip", "netns", "add", namespace)
    try:
        run("ip", "link", "add", host, "type", "veth", "peer", "name", peer)
        run("ip", "link", "set", peer, "netns", namespace)
        run("ip", "address", "add", ADDRESS + "/30", "dev", host)
        run("ip", "link", "set", host, "up")
        run("ip", "-n", namespace, "address", "add", PEER + "/30", "dev", peer)
        run("ip", "-n", namespace, "link", "set", peer, "up")
        run("ip", "-n", namespace, "link", "set", "lo", "up")
        policy = run(
            sys.executable,
            str(INFRA / "network_rules.py"),
            str(INFRA / "cloud-computer.nft"),
            PEER,
            capture=True,
        )
        run("nft", "-f", "-", text=policy)
        changed = True
        run(
            "ip",
            "netns",
            "exec",
            namespace,
            sys.executable,
            "-c",
            REQUEST,
            text=json.dumps({"key": key}),
        )
        listener = subprocess.Popen(
            ["ip", "netns", "exec", namespace, sys.executable, "-c", LISTENER],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 10
        while True:
            try:
                with socket.create_connection((PEER, 8081), timeout=0.5):
                    break
            except OSError:
                assert time.monotonic() < deadline, "The private test listener never started"
                time.sleep(0.1)
        run("runuser", "-u", "cc-browser", "--", sys.executable, "-c", CONNECT)
        print("PASS: an established reply exception grants no new browser private connections")
    finally:
        try:
            if changed:
                run("nft", "-f", "-", text="delete table inet cloud_computer\n" + saved)
        finally:
            if listener is not None:
                listener.terminate()
                listener.wait(timeout=5)
            subprocess.run(["ip", "netns", "delete", namespace], check=False)
            subprocess.run(["ip", "link", "delete", host], check=False, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--key")
    parser.add_argument("--key-stdin", action="store_true")
    arguments = parser.parse_args()
    secret = sys.stdin.read().strip() if arguments.key_stdin else arguments.key
    assert secret
    verify(secret)
