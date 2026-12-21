"""The engine finds the profile's files through `atlas.paths` alone, so a test's throwaway
`ATLAS_HOME` and a profile on the server both hold: this fails, in `atlas/` outside `paths.py`, a
read of the user's home folder (`Path.home()`, `expanduser`), the `ATLAS_HOME` variable, or a
path with a `.atlas` folder in it, but in the files `READS_A_HOME` lists with why."""

import ast
import textwrap
from pathlib import Path

_ENGINE = Path(__file__).resolve().parent.parent / "atlas"
_PATHS = _ENGINE / "paths.py"
THE_FIX = (
    "take the path from atlas.paths (atlas_home(), config_file(), database(), ...), adding a "
    "function there for a new file"
)

# Each file that reads a home folder itself, and why that isn't the profile's own path.
READS_A_HOME = {
    "atlas/api/code_git_ops.py": (
        "scans the user's home code folders to discover local git repositories"
    ),
    "atlas/api/code_importer.py": (
        "scans the user's ~/.claude and ~/.codex directories when importing into Atlas Code"
    ),
    "atlas/cloud_computer_docker.py": "hands `docker` the user's HOME, where it finds its contexts",
    "atlas/debug_report.py": "writes the user's home folder `~` in a report that goes public",
    "atlas/devices/local_folders.py": (
        "the home folder whose Desktop, Documents and Downloads Files reads on Linux and Windows"
    ),
    "atlas/harness/claude_subscription.py": "asks the user's own Claude Code in their home folder",
    "atlas/harness/codex_program.py": "reads Codex's own model cache in the user's home folder",
    "atlas/integrations/mcp_stdio.py": (
        "strips ATLAS_HOME from child stdio MCP process environments"
    ),
    "atlas/node/handlers.py": (
        "discovers repositories under the remote machine's home directory when no root is given"
    ),
    "atlas/prompt_command.py": "points ATLAS_HOME at a throwaway sample user while a prompt builds",
    "atlas/ssh_hosts.py": "reads the user's ~/.ssh/config to list SSH machines for Atlas Code",
    "atlas/tools/code_local_sandbox.py": (
        "strips host ATLAS_HOME from sandboxed shell environments"
    ),
    "atlas/tools/code_skills.py": (
        "scans <workspace>/.atlas/skills inside the user's repository workspace"
    ),
}


def _docstrings(tree: ast.AST) -> set[int]:
    return {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    }


def _reads_a_home(node: ast.AST) -> bool:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        called = node.func
        if called.attr == "expanduser":
            return True
        held = called.value
        named = held.id if isinstance(held, ast.Name) else getattr(held, "attr", "")
        return called.attr == "home" and named == "Path"
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value == "ATLAS_HOME" or ".atlas" in node.value.split("/")
    return False


def home_reads(source: str) -> list[int]:
    """The line of each read of a home folder in `source`, its docstrings and comments aside."""
    tree = ast.parse(source)
    told = _docstrings(tree)
    return sorted(
        {
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.expr) and id(node) not in told and _reads_a_home(node)
        }
    )


def test_the_engine_reads_the_profiles_paths_only_from_atlas_paths() -> None:
    found: dict[str, list[int]] = {}
    for path in sorted(_ENGINE.rglob("*.py")):
        if path != _PATHS and (lines := home_reads(path.read_text())):
            found[str(path.relative_to(_ENGINE.parent))] = lines
    unlisted = {path: lines for path, lines in found.items() if path not in READS_A_HOME}

    assert not unlisted, f"{unlisted} read a home folder outside atlas.paths: {THE_FIX}"
    assert set(READS_A_HOME) <= set(found), (
        f"{set(READS_A_HOME) - set(found)} read no home folder now: take them out of READS_A_HOME"
    )


def test_the_check_sees_each_way_to_read_a_home_folder() -> None:
    source = textwrap.dedent(
        '''
        """Reads ~/.atlas/config.yaml."""
        home = Path.home()
        mac = local_folders.home()
        pattern = r"~/\\.atlas/credentials"
        mine = Path("~/notes").expanduser()
        held = os.environ.get("ATLAS_HOME")
        profile = home / ".atlas" / "atlas.db"
        repository = folder / ".atlas/skills"
        previews = folder / ".atlas-previews"
        # ~/.atlas
        '''
    )

    assert home_reads(source) == [3, 6, 7, 8, 9]
