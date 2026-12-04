"""What a call of a tool on the user's Mac tells the model while the Mac that serves it is asleep
or gone, in the words of the Task note of a run that starts without it
(`capabilities.MAC_OFFLINE`): to do the rest of the work without it. Where the engine's own Device
reads the files, the computer is named as `files_computer` calls it."""

from atlas import files_computer

WITHOUT_THE_MAC = "Do the rest of the work without the user's Mac; Mac work waits until it's back."


def without_the_users_computer() -> str:
    """`WITHOUT_THE_MAC`, naming the computer whose files Files reads as `files_computer` does."""
    computer = files_computer.word()
    if computer == "Mac":
        return WITHOUT_THE_MAC
    return f"Do the rest of the work without the user's {computer}; its files wait until it's back."
