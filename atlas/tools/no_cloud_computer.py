"""What a tool that runs on the cloud computer says when the profile has none: the words alone, a
leaf the scope check (`action_context`) and the tools share."""

NO_CLOUD_COMPUTER = (
    "This Atlas has no cloud computer, so it can't open web pages. Work from the user's connected"
    " apps and the other tools you have instead."
)
NO_WHOLE_CLOUD_COMPUTER = (
    "This Atlas browses with Atlas's Chrome on the user's own computer, which only browses: it"
    " has no cloud computer for commands, files or repositories. Work from the user's connected"
    " apps, their registered computers and the other tools you have instead."
)
NO_COMPUTER_FOR_COMMANDS = (
    "This Atlas has no cloud computer to run commands on. To run a command on the user's Mac"
    " instead, call ListMachines and pass its machineId; to work with a file, use the tools that"
    " reach it (Read, the Mac's file tools, the connected apps)."
)
