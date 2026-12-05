"""What a tool that runs on the cloud computer says when the profile has none, Shell's by which of
the user's computers run commands instead: words the scope check (`action_context`) and the tools
share."""

import sqlite3

from atlas import files_computer
from atlas.store import devices as stored

NO_CLOUD_COMPUTER = (
    "This Atlas has no cloud computer, so it can't open web pages. Work from the user's connected"
    " apps and the other tools you have instead."
)
NO_WHOLE_CLOUD_COMPUTER = (
    "This Atlas browses with Atlas's Chrome on the user's own computer, which only browses: it"
    " has no cloud computer for commands, files or repositories. Work from the user's connected"
    " apps, their registered computers and the other tools you have instead."
)
_NO_COMPUTER_FOR_COMMANDS = (
    "This Atlas has no cloud computer to run commands on. To run a command on the user's Mac"
    " instead, call ListMachines and pass its machineId; to work with a file, use the tools that"
    " reach it (Read, the Mac's file tools, the connected apps)."
)
# Where no Mac app runs Shell's commands, Shell runs none on the user's own computers either.
_NO_COMPUTER_OFF_A_MAC = (
    "This Atlas has no cloud computer to run commands on, and Shell runs none on the user's own"
    " computers here; to work with a file, use the tools that reach it (Read, the computer's file"
    " tools, the connected apps)."
)


# Where a Windows PC's Atlas has Commands on, RunComputerCommand runs commands there, Shell none.
_NO_COMPUTER_ON_A_PC = (
    "This Atlas has no cloud computer to run commands on, and Shell runs none on the user's PC. To"
    " run a command on the PC instead, use RunComputerCommand; to work with a file, use the tools"
    " that reach it (Read, the computer's file tools, the connected apps)."
)


def no_computer_for_commands(database: sqlite3.Connection) -> str:
    """What Shell says with no cloud computer: where a Mac app runs its commands, to pass that
    Mac's machineId (`files_computer.commands_on_a_mac`); where a Windows PC's Atlas is
    remembered with Commands on, to use RunComputerCommand; else that no command runs."""
    if files_computer.commands_on_a_mac():
        return _NO_COMPUTER_FOR_COMMANDS
    if any(d.platform == "windows" for d in stored.with_connector(database, "mac_commands")):
        return _NO_COMPUTER_ON_A_PC
    return _NO_COMPUTER_OFF_A_MAC
