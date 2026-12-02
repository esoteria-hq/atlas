"""Transfer validated skill assets into a task and execute helpers in its cloud sandbox."""

import base64
import hashlib
import json
import shlex

# The program that runs a helper of each file type; skill_run refuses any other.
HELPER_RUNTIMES = {".py": "python3", ".js": "node", ".sh": "bash"}

_RUNTIMES = "RUNTIMES=" + json.dumps(HELPER_RUNTIMES) + "\n"

PREPARE = (
    _RUNTIMES
    + r"""import base64,hashlib,json,os,pathlib,subprocess,sys,tempfile
manifest=pathlib.Path(sys.argv[1])
payload=json.loads(manifest.read_text())
root=pathlib.Path(tempfile.mkdtemp(prefix="atlas-skill-",dir=".")).resolve()
for name,member in payload["files"].items():
    data=base64.b64decode((manifest.parent/member["path"]).read_text(),validate=True)
    if hashlib.sha256(data).hexdigest()!=member["digest"]:
        raise ValueError("A transferred skill asset changed.")
    path=root/name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(data)
entry=root/payload["entrypoint"]
program=RUNTIMES.get(entry.suffix)
if program is None:
    print(json.dumps({"error":"Unsupported helper runtime. Use the task terminal."}))
    sys.exit(1)
prepared=pathlib.Path("/opt/cloud-computer/document-runtime/bin/python")
if program=="python3" and prepared.exists() and not payload["packages"]:
    program=str(prepared)
if payload["packages"]:
    if program!="python3":
        print(json.dumps({"error":"Python packages cannot prepare a non-Python helper."}))
        sys.exit(1)
    environment=root/".venv"
    subprocess.run(["python3","-m","venv","--system-site-packages",str(environment)],check=True,stdout=sys.stderr)
    program=str(environment/"bin"/"python")
    subprocess.run([program,"-m","pip","install",*payload["packages"]],check=True,stdout=sys.stderr)
os.environ["ATLAS_SKILL_DIR"]=str(root)
result=subprocess.run([program,str(entry),*payload["arguments"]],input=payload["stdin"],text=True)
sys.exit(result.returncode)
"""
)


def transfer(
    files: dict[str, bytes],
    entrypoint: str,
    arguments: list[str],
    packages: tuple[str, ...],
    stdin: str,
    identity: str,
) -> tuple[dict[str, str], str]:
    """Keep binary assets out of shell arguments; the authorized text writer transfers base64.
    The files go where the helper's command starts, the task folder."""
    staged = ".atlas-skill-transfer/" + identity
    payload = {
        "files": {
            name: {"path": str(index) + ".b64", "digest": hashlib.sha256(content).hexdigest()}
            for index, (name, content) in enumerate(files.items())
        },
        "entrypoint": entrypoint,
        "arguments": arguments,
        "packages": packages,
        "stdin": stdin,
    }
    manifest = json.dumps(payload)
    if len(manifest.encode()) > 512 * 1024:
        raise ValueError("Helper arguments and stdin exceed the transfer limit.")
    members = {
        staged + "/" + str(index) + ".b64": base64.b64encode(content).decode()
        for index, content in enumerate(files.values())
    }
    members[staged + "/manifest.json"] = manifest
    command = "python3 -c " + shlex.quote(PREPARE) + " " + shlex.quote(staged + "/manifest.json")
    return members, command
